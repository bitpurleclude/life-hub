# -*- coding: utf-8 -*-
"""标准库 IMAP 只读拉取器：支持 UIDVALIDITY 增量游标、163/QQ ID 握手、BODY.PEEK[] 只读抓取与安全上限。"""
from __future__ import annotations

import imaplib
import logging
import re
import ssl
from dataclasses import dataclass

logger = logging.getLogger("lifehub.mail_fetcher")

DEFAULT_TIMEOUT_SECONDS = 30
DEFAULT_MAX_MESSAGES = 50
DEFAULT_MAX_BYTES = 10 * 1024 * 1024  # 单封邮件上限 10MB
UIDVALIDITY_RE = re.compile(r"UIDVALIDITY\s+(\d+)", re.IGNORECASE)
RFC822_SIZE_RE = re.compile(r"RFC822\.SIZE\s+(\d+)", re.IGNORECASE)


class MailFetchError(RuntimeError):
    """IMAP 拉取或连接过程中的异常。"""


@dataclass(frozen=True)
class FetchedEmail:
    uid: int
    raw_bytes: bytes


@dataclass(frozen=True)
class FetchBatch:
    uidvalidity: int | None
    last_uid: int
    emails: tuple[FetchedEmail, ...]
    skipped_oversize: int = 0


def _extract_uidvalidity(client: imaplib.IMAP4_SSL, examine_data: list) -> int | None:
    try:
        code, resp = client.response("UIDVALIDITY")
        if resp:
            for item in resp:
                raw = item.decode("ascii", errors="ignore") if isinstance(item, bytes) else str(item)
                digits = re.search(r"\d+", raw)
                if digits:
                    return int(digits.group(0))
    except Exception:
        pass
    for item in examine_data or []:
        raw = item.decode("ascii", errors="ignore") if isinstance(item, bytes) else str(item)
        m = UIDVALIDITY_RE.search(raw)
        if m:
            return int(m.group(1))
    return None


def _send_imap_id_safe(client: imaplib.IMAP4_SSL) -> None:
    """兼容 163/126/yeah.net 等邮箱要求的 RFC2971 ID 握手；不支持时静默跳过。"""
    try:
        if "ID" not in getattr(client, "capabilities", ()):
            return
        if "ID" not in imaplib.Commands:
            imaplib.Commands["ID"] = ("AUTH", "SELECTED")
        client._simple_command("ID", '("name" "life-hub" "version" "1.0" "vendor" "lifehub")')
    except Exception as exc:
        logger.debug("跳过 IMAP ID 握手：%s", exc)


class ImapMailFetcher:
    """纯标准库只读 IMAP 客户端（EXAMINE + BODY.PEEK[]，不修改邮件已读状态、不删除邮件）。"""

    def __init__(
        self,
        *,
        host: str,
        port: int = 993,
        username: str,
        password: str,
        folder: str = "INBOX",
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
        max_messages: int = DEFAULT_MAX_MESSAGES,
        max_bytes: int = DEFAULT_MAX_BYTES,
    ):
        self.host = host.strip()
        self.port = int(port)
        self.username = username.strip()
        self.password = password
        self.folder = (folder or "INBOX").strip()
        self.timeout_seconds = max(5, int(timeout_seconds))
        self.max_messages = max(1, int(max_messages))
        self.max_bytes = max(64 * 1024, int(max_bytes))

    def fetch_new(self, *, last_uid: int = 0, known_uidvalidity: int | None = None) -> FetchBatch:
        ctx = ssl.create_default_context()
        client: imaplib.IMAP4_SSL | None = None
        try:
            client = imaplib.IMAP4_SSL(
                self.host,
                self.port,
                ssl_context=ctx,
                timeout=self.timeout_seconds,
            )
            typ, _ = client.login(self.username, self.password)
            if typ != "OK":
                raise MailFetchError("IMAP 登录失败，请检查邮箱账号与授权码")

            _send_imap_id_safe(client)

            # 只读方式打开目录，绝不修改原邮箱状态
            typ, examine_data = client.select(self.folder, readonly=True)
            if typ != "OK":
                raise MailFetchError(f"无法打开邮箱目录 {self.folder}")

            uidvalidity = _extract_uidvalidity(client, examine_data)
            cursor = max(0, int(last_uid))
            if known_uidvalidity is not None and uidvalidity is not None and int(known_uidvalidity) != int(uidvalidity):
                logger.info("邮箱 UIDVALIDITY 变更（%s -> %s），重置增量游标", known_uidvalidity, uidvalidity)
                cursor = 0

            # 搜索 UID > cursor 的全部新邮件（专用转发邮箱里全部为账单转发，不限制 From 以兼容转发改写）
            criteria = f"UID {cursor + 1}:*" if cursor > 0 else "ALL"
            typ, search_data = client.uid("SEARCH", None, criteria)
            if typ != "OK":
                raise MailFetchError("IMAP UID SEARCH 失败")

            raw_uids = search_data[0].decode("ascii", errors="ignore").split() if search_data and search_data[0] else []
            uids = sorted(u for u in (int(x) for x in raw_uids if x.isdigit()) if u > cursor)
            if not uids:
                return FetchBatch(uidvalidity=uidvalidity, last_uid=cursor, emails=())

            target_uids = uids[: self.max_messages]
            fetched: list[FetchedEmail] = []
            skipped_oversize = 0
            max_seen_uid = cursor

            for uid in target_uids:
                # 先查大小，拒绝超限邮件避免内存膨胀
                styp, sdata = client.uid("FETCH", str(uid), "(RFC822.SIZE)")
                if styp == "OK" and sdata:
                    size_str = " ".join(
                        item.decode("ascii", errors="ignore") if isinstance(item, bytes) else str(item)
                        for item in sdata
                        if item is not None
                    )
                    m_size = RFC822_SIZE_RE.search(size_str)
                    if m_size and int(m_size.group(1)) > self.max_bytes:
                        logger.warning("跳过超大邮件 UID=%s（%s bytes > 上限 %s）", uid, m_size.group(1), self.max_bytes)
                        skipped_oversize += 1
                        max_seen_uid = max(max_seen_uid, uid)
                        continue

                # BODY.PEEK[] 只读拉取，绝不触发 \Seen 标记
                ftyp, fdata = client.uid("FETCH", str(uid), "(BODY.PEEK[])")
                if ftyp != "OK" or not fdata:
                    continue
                raw_payload = b""
                for part in fdata:
                    if isinstance(part, tuple) and len(part) >= 2 and isinstance(part[1], (bytes, bytearray)):
                        raw_payload = bytes(part[1])
                        break
                if not raw_payload:
                    continue
                if len(raw_payload) > self.max_bytes:
                    skipped_oversize += 1
                    max_seen_uid = max(max_seen_uid, uid)
                    continue
                fetched.append(FetchedEmail(uid=uid, raw_bytes=raw_payload))
                max_seen_uid = max(max_seen_uid, uid)

            return FetchBatch(
                uidvalidity=uidvalidity,
                last_uid=max_seen_uid,
                emails=tuple(fetched),
                skipped_oversize=skipped_oversize,
            )
        except MailFetchError:
            raise
        except (imaplib.IMAP4.error, OSError, TimeoutError, ssl.SSLError) as exc:
            raise MailFetchError(f"连接或拉取邮箱失败：{exc}") from exc
        finally:
            if client is not None:
                try:
                    client.logout()
                except Exception:
                    pass
