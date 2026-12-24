# -*- coding: utf-8 -*-
"""全渠道统一账单编排器（BillPipeline）：

整合网页混合上传、密码截图云端 VLM 提密、常用密码簿自动试解、加密原件挂起补解锁、
IMAP 邮件自动同步（含加密 PDF/ZIP 附件）与无损重解析。
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from lifehub.core.billing.adapters.cmb_credit_daily import is_cmb_credit_daily
from lifehub.core.billing.adapters.cmb_debit_alert import is_cmb_debit_alert
from lifehub.core.billing.registry import parse_bill_payload
from lifehub.core.billing.types import BillParseError
from lifehub.core.statements import detect_bank, parse_eml_bytes, parse_statement_document
from lifehub.core.statements.types import StatementParseError
from lifehub.infra.decrypt import (
    BillDecryptError,
    decrypt_pdf_bytes,
    decrypt_zip_bytes,
    extract_pdf_content,
    probe_encryption,
)
from lifehub.infra.llm import LLMClientError, VisionClient
from lifehub.infra.notify import send_webhook
from lifehub.infra.secret_vault import SecretVault, SecretVaultError
from lifehub.infra.time import SHANGHAI_TZ
from lifehub.ledger import PLATFORM_LABELS, Ledger
from lifehub.mail_fetcher import ImapMailFetcher, MailFetchError
from lifehub.settings import Settings
from lifehub.statement_sync import _suggest_categories_via_deepseek

logger = logging.getLogger("lifehub.bill_pipeline")

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
BILL_EXTS = {".pdf", ".zip", ".xlsx", ".csv", ".eml", ".html", ".htm"}


class BillPipelineError(RuntimeError):
    """全渠道账单编排层异常。"""


def _guess_channel_hint(filename: str) -> tuple[str, str]:
    """仅作密码簿/VLM 候选排序线索，不用于最终解析路由（最终路由完全看解密后的内容特征）。"""
    low = (filename or "").lower()
    if "微信" in low or "wechat" in low:
        return "wechat", "微信"
    if "支付宝" in low or "alipay" in low:
        return "alipay", "支付宝"
    if "招商" in low or "招行" in low or "cmb" in low:
        return "cmb_credit", "招商"
    if "工商" in low or "工行" in low or "icbc" in low or "牡丹" in low:
        return "icbc_credit", "工商"
    if "农商" in low or "农信" in low:
        return "bank_debit", "农商"
    if "建设" in low or "建行" in low or "ccb" in low:
        return "bank_debit", "建设"
    if "农业" in low or "农行" in low or "abc" in low:
        return "bank_debit", "农业"
    if "中国银行" in low or "中行" in low or "boc" in low:
        return "bank_debit", "中国银行"
    if low.endswith(".pdf"):
        return "bank_debit", ""
    return "unknown", ""


def _guess_mime(filename: str, content_type: str = "") -> str:
    if content_type and content_type.startswith("image/"):
        return content_type
    ext = Path(filename or "").suffix.lower()
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".bmp": "image/bmp",
    }.get(ext, "image/png")


class BillPipeline:
    """全渠道账单统一处理管道（兼容原 StatementSyncRunner 调度与接口）。"""

    def __init__(
        self,
        *,
        settings: Settings,
        ledger_provider: Callable[[], Ledger | None],
        ledger_manager_provider: Callable[[], Any] | None = None,
        fetcher_factory: Callable[[], ImapMailFetcher] | None = None,
        vision_client_factory: Callable[[], VisionClient | None] | None = None,
        vault: SecretVault | None = None,
    ):
        self.settings = settings
        self._ledger_provider = ledger_provider
        self._ledger_manager_provider = ledger_manager_provider
        self._fetcher_factory = fetcher_factory
        self._vision_client_factory = vision_client_factory
        self._vault = vault or SecretVault.from_settings(
            settings.vault_master_key,
            key_file=settings.effective_vault_key_file,
        )
        self._run_lock = threading.Lock()

    @property
    def vault(self) -> SecretVault:
        return self._vault

    @property
    def is_running(self) -> bool:
        return self._run_lock.locked()

    @property
    def mail_configured(self) -> bool:
        return self.settings.mail_configured or self._fetcher_factory is not None

    @property
    def vision_configured(self) -> bool:
        return self.settings.vision_configured or self._vision_client_factory is not None

    @property
    def mailbox_key(self) -> str:
        host = self.settings.mail_imap_host or "custom"
        user = self.settings.mail_imap_user or "default"
        folder = self.settings.mail_imap_folder or "INBOX"
        return f"{host}:{user}:{folder}"

    @property
    def webhook_url(self) -> str | None:
        return self.settings.statement_webhook_url or self.settings.radar_webhook_url

    def _build_vision_client(self) -> VisionClient | None:
        if self._vision_client_factory is not None:
            return self._vision_client_factory()
        if not self.settings.vision_configured:
            return None
        return VisionClient(
            api_key=self.settings.effective_vision_api_key or "",
            base_url=self.settings.vision_base_url or "",
            model=self.settings.vision_model or "",
        )

    def _build_fetcher(self) -> ImapMailFetcher:
        if self._fetcher_factory is not None:
            return self._fetcher_factory()
        if not self.settings.mail_configured:
            raise BillPipelineError("服务端尚未配置邮箱 IMAP 参数（LIFEHUB_MAIL_IMAP_HOST / USER / PASSWORD）")
        return ImapMailFetcher(
            host=self.settings.mail_imap_host or "",
            port=self.settings.mail_imap_port,
            username=self.settings.mail_imap_user or "",
            password=self.settings.mail_imap_password or "",
            folder=self.settings.mail_imap_folder,
        )

    def _store_raw_file(self, raw_bytes: bytes, *, bucket: str, sha256: str, ext: str) -> str:
        if self.settings.demo:
            return f"(演示原件:{sha256[:12]}{ext})"
        root = self.settings.effective_statement_dir
        safe_bucket = re.sub(r"[^a-zA-Z0-9_-]+", "_", bucket or "uploads")
        ym = datetime.now(SHANGHAI_TZ).strftime("%Y-%m")
        target_dir = root / safe_bucket / ym
        target_dir.mkdir(parents=True, exist_ok=True)
        safe_ext = ext if ext.startswith(".") else (f".{ext}" if ext else ".bin")
        target = target_dir / f"{sha256[:16]}{safe_ext}"
        if not target.exists():
            target.write_bytes(raw_bytes)
        return str(target)

    def _store_envelope(self, inner_format: str, decrypted_bytes: bytes, *, sha256: str) -> str:
        """将一次性密码解开的内层账单用服务端主密钥信封加密落盘，后续升级解析器免密重解析。"""
        if self.settings.demo or not decrypted_bytes:
            return ""
        root = self.settings.effective_statement_dir / "envelopes"
        root.mkdir(parents=True, exist_ok=True)
        payload = f"{inner_format}\n".encode("utf-8") + decrypted_bytes
        enc = self._vault.encrypt_bytes(payload, aad=f"envelope:{sha256}")
        target = root / f"{sha256[:16]}.enc"
        target.write_bytes(enc)
        return str(target)

    def _load_envelope(self, envelope_path: str, *, sha256: str) -> tuple[str, bytes] | None:
        p = Path(envelope_path or "")
        if not p.is_file():
            return None
        try:
            raw = self._vault.decrypt_bytes(p.read_bytes(), aad=f"envelope:{sha256}")
            nl = raw.find(b"\n")
            if nl <= 0:
                return None
            return raw[:nl].decode("utf-8"), raw[nl + 1 :]
        except Exception as exc:
            logger.warning("读取账单信封快照失败（回退原件重解）：%s", exc)
            return None

    def extract_passwords_from_images(self, images: list[tuple[str, str, bytes]]) -> list[dict[str, Any]]:
        """调用云端视觉大模型从一次性密码截图中提取密码候选（图片仅驻内存，不落盘）。"""
        if not images:
            return []
        client = self._build_vision_client()
        if client is None:
            raise BillPipelineError(
                "尚未配置视觉大模型参数（LIFEHUB_VISION_BASE_URL / LIFEHUB_VISION_MODEL），无法识别密码截图，请直接手填密码"
            )
        all_cands: list[dict[str, Any]] = []
        seen: set[str] = set()
        for fname, ctype, data in images:
            if not data:
                continue
            try:
                items = client.extract_bill_passwords(
                    data,
                    mime_type=_guess_mime(fname, ctype),
                    filename=fname,
                )
            except LLMClientError as exc:
                raise BillPipelineError(f"识别密码截图失败（{fname}）：{exc}") from exc
            for item in items:
                val = str(item.get("value") or "").strip()
                if not val or val in seen:
                    continue
                seen.add(val)
                all_cands.append(item)
        all_cands.sort(key=lambda x: float(x.get("confidence") or 0.0), reverse=True)
        return all_cands

    def _ordered_password_candidates(
        self,
        *,
        led: Ledger | None,
        explicit_passwords: list[str],
        vlm_candidates: list[dict[str, Any]],
        filename: str,
        channel_hint: str,
        institution_hint: str,
        account_id: int | None = None,
    ) -> list[tuple[str, str, int | None]]:
        """构造有序尝试队列：(密码, 解锁方式, secret_id)。"""
        out: list[tuple[str, str, int | None]] = []
        seen: set[str] = set()

        def _push(pwd: str, method: str, sid: int | None = None) -> None:
            s = (pwd or "").strip()
            if not s or s in seen:
                return
            seen.add(s)
            out.append((s, method, sid))

        # 1. 手填密码最优先
        for p in explicit_passwords:
            _push(p, "manual_input")

        # 2. VLM 截图候选：命中同渠道/同银行的排最前
        low_name = (filename or "").lower()
        def _vlm_rank(c: dict[str, Any]) -> tuple[int, float]:
            src = str(c.get("source_hint") or "unknown")
            bh = str(c.get("bank_hint") or "")
            score = 0
            if src != "unknown" and (src == channel_hint or (src == "bank" and channel_hint in {"bank_debit", "cmb_credit", "icbc_credit"})):
                score += 2
            if bh and (bh in institution_hint or bh.lower() in low_name):
                score += 3
            return (score, float(c.get("confidence") or 0.0))

        for cand in sorted(vlm_candidates, key=_vlm_rank, reverse=True):
            _push(str(cand.get("value") or ""), "vlm_screenshot")

        # 3. 加密密码簿：按 account_id > institution > global 排序自动试解
        if led is not None:
            secrets_rows = led.list_secrets_internal()

            def _sec_rank(r: dict[str, Any]) -> tuple[int, str]:
                if account_id is not None and r.get("account_id") == account_id:
                    tier = 3
                elif r.get("scope") == "institution" and r.get("institution") and (
                    str(r["institution"]) in institution_hint or str(r["institution"]).lower() in low_name
                ):
                    tier = 2
                elif r.get("scope") == "global":
                    tier = 1
                else:
                    tier = 0
                return (tier, str(r.get("last_used_at") or ""))

            for srow in sorted(secrets_rows, key=_sec_rank, reverse=True):
                try:
                    plain = self._vault.decrypt_text(str(srow["ciphertext_b64"]), aad=f"secret:{srow['scope']}")
                except SecretVaultError:
                    continue
                _push(plain, "vault_auto", int(srow["id"]))

        return out

    def save_secret_to_vault(
        self,
        led: Ledger,
        *,
        password: str,
        label: str,
        scope: str = "account",
        account_id: int | None = None,
        institution: str = "",
        hint: str = "",
    ) -> dict[str, Any]:
        pwd = (password or "").strip()
        if not pwd:
            raise BillPipelineError("密码不能为空")
        if scope not in {"account", "institution", "global"}:
            raise BillPipelineError(f"不支持的作用域：{scope}")
        ct = self._vault.encrypt_text(pwd, aad=f"secret:{scope}")
        return led.add_secret(
            scope=scope,
            account_id=account_id,
            institution=institution,
            label=(label or "常用账单密码").strip()[:60],
            ciphertext_b64=ct,
            hint=(hint or "").strip()[:120],
        )

    def _decrypt_inner_bytes(
        self,
        raw_bytes: bytes,
        *,
        filename: str,
        file_format: str,
        candidates: list[tuple[str, str, int | None]],
    ) -> tuple[bool, str, bytes, str, str | None, int | None, bool, str]:
        """递归解包 ZIP / 解密 PDF，返回 (ok, inner_fmt, inner_bytes, unlock_method, matched_pwd, secret_id, is_encrypted, err)."""
        probe = probe_encryption(raw_bytes, filename=filename)
        pwds = [c[0] for c in candidates]
        pwd_meta = {c[0]: (c[1], c[2]) for c in candidates}

        if probe.file_format == "zip":
            res = decrypt_zip_bytes(raw_bytes, pwds)
            if not res.ok:
                return False, probe.inner_format or "zip", b"", "none", None, None, probe.is_encrypted, res.error
            method, sid = pwd_meta.get(res.matched_password or "", ("none", None))
            inner_bytes = res.decrypted_bytes
            inner_name = res.inner_filename or filename
            inner_fmt = res.inner_format
            # 若压缩包内仍套着加密 PDF（部分银行导出习惯），继续用同一密码池递归解开
            if inner_fmt == "pdf":
                inner_probe = probe_encryption(inner_bytes, filename=inner_name)
                if inner_probe.is_encrypted:
                    pdf_res = decrypt_pdf_bytes(inner_bytes, pwds)
                    if not pdf_res.ok:
                        return False, "pdf", b"", "none", None, None, True, pdf_res.error
                    pm, psid = pwd_meta.get(pdf_res.matched_password or "", (method, sid))
                    return True, "pdf", pdf_res.decrypted_bytes, pm, pdf_res.matched_password or res.matched_password, psid, True, ""
            return True, inner_fmt, inner_bytes, method, res.matched_password, sid, probe.is_encrypted, ""

        if probe.file_format == "pdf":
            if not probe.is_encrypted:
                return True, "pdf", raw_bytes, "none", None, None, False, ""
            pdf_res = decrypt_pdf_bytes(raw_bytes, pwds)
            if not pdf_res.ok:
                return False, "pdf", b"", "none", None, None, True, pdf_res.error
            method, sid = pwd_meta.get(pdf_res.matched_password or "", ("manual_input", None))
            return True, "pdf", pdf_res.decrypted_bytes, method, pdf_res.matched_password, sid, True, ""

        return True, probe.file_format or file_format, raw_bytes, "none", None, None, False, ""

    def ingest_file(
        self,
        raw_bytes: bytes,
        *,
        filename: str = "",
        source_type: str = "web_upload",
        explicit_passwords: list[str] | None = None,
        vlm_candidates: list[dict[str, Any]] | None = None,
        save_secret: bool = False,
        secret_label: str = "",
        secret_scope: str = "account",
        existing_doc_id: int | None = None,
        existing_stored_path: str | None = None,
        dry_run: bool = False,
        require_recognized: bool = True,
    ) -> dict[str, Any]:
        """解析并入账单个全渠道账单文件（自动处理加密探测、密码试解、核平与跨源消重）。"""
        if not raw_bytes:
            raise BillPipelineError(f"文件 {filename or '未命名'} 内容为空")

        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        led = self._ledger_provider()
        if led is None and not dry_run:
            raise BillPipelineError("本地账本未连接（未配置 LIFEHUB_LEDGER_DB）")

        if not dry_run and existing_doc_id is None and led is not None:
            dup = led.find_bill_document_by_sha256(sha256)
            if dup is not None and dup.get("status") == "imported":
                return {
                    "status": "duplicate",
                    "document_id": int(dup["id"]),
                    "filename": filename or dup.get("orig_filename") or "",
                    "channel": dup.get("channel") or "unknown",
                    "channel_label": PLATFORM_LABELS.get(dup.get("channel") or "", dup.get("channel") or "未知"),
                    "bill_period": dup.get("bill_period") or "",
                    "rows_new": 0,
                    "rows_dup": int(dup.get("rows_total") or 0),
                    "rows_cross_deduped": 0,
                    "is_encrypted": bool(dup.get("is_encrypted")),
                    "unlock_method": dup.get("unlock_method") or "none",
                    "message": f"跳过已导入账单：{dup.get('orig_filename') or filename}",
                }

        probe = probe_encryption(raw_bytes, filename=filename)
        channel_hint, inst_hint = _guess_channel_hint(filename)
        email_meta: dict[str, Any] | None = None
        work_bytes = raw_bytes
        work_filename = filename
        work_format = probe.file_format

        # 若为邮件 .eml，先解包判断是否为银行邮件；若仅含 PDF/ZIP 附件（如工行加密 PDF），无缝转入附件解锁流！
        if probe.file_format == "eml":
            doc = parse_eml_bytes(raw_bytes)
            bank = detect_bank(doc)
            is_cmb_alert = is_cmb_debit_alert(doc)
            is_cmb_daily = is_cmb_credit_daily(doc)
            email_meta = {
                "message_id": doc.message_id or None,
                "subject": doc.normalized_subject or doc.subject,
                "sender": doc.sender,
                "date": doc.date_header or None,
            }
            if bank is None and not is_cmb_alert and not is_cmb_daily and not doc.attachments:
                if require_recognized:
                    raise BillPipelineError(f"未识别为支持的银行对账单邮件：{filename or doc.normalized_subject or '无主题'}")
                return {"status": "ignored", "filename": filename, "channel": "unknown", "message": "非银行对账单邮件"}

            if is_cmb_alert and bank is None:
                channel_hint = "bank_debit"
                inst_hint = "招商"
            elif is_cmb_daily:
                channel_hint = "cmb_credit"
                inst_hint = "招商"
            elif bank is not None:
                channel_hint = bank
                inst_hint = "招商" if bank == "cmb_credit" else "工商"
                # 先尝试正文 HTML 直接解析；若正文缺表且带 PDF/ZIP 附件，则转入附件解密通道
                try:
                    _stmt, _recon = parse_statement_document(doc)
                    # HTML 直接可用，保持 eml 进入标准路由
                except StatementParseError:
                    pdf_or_zip = next(
                        (
                            a
                            for a in doc.attachments
                            if a.filename.lower().endswith((".pdf", ".zip")) or "pdf" in a.content_type.lower()
                        ),
                        None,
                    )
                    if pdf_or_zip is not None:
                        work_bytes = pdf_or_zip.payload
                        work_filename = pdf_or_zip.filename or f"{bank}.pdf"
                        work_format = probe_encryption(work_bytes, filename=work_filename).file_format

        ext = Path(work_filename or filename or "").suffix.lower() or f".{probe.file_format}"
        stored_path = existing_stored_path or (
            "" if dry_run else self._store_raw_file(raw_bytes, bucket=channel_hint or "uploads", sha256=sha256, ext=ext)
        )

        # 组装候选密码队列并尝试内存解密
        candidates = self._ordered_password_candidates(
            led=led,
            explicit_passwords=list(explicit_passwords or ()),
            vlm_candidates=list(vlm_candidates or ()),
            filename=work_filename or filename,
            channel_hint=channel_hint,
            institution_hint=inst_hint,
        )
        ok_dec, inner_fmt, inner_bytes, unlock_method, matched_pwd, matched_sid, is_enc, dec_err = self._decrypt_inner_bytes(
            work_bytes,
            filename=work_filename or filename,
            file_format=work_format,
            candidates=candidates,
        )

        if not ok_dec:
            if dry_run:
                return {
                    "status": "needs_password",
                    "filename": filename,
                    "channel": channel_hint,
                    "channel_label": PLATFORM_LABELS.get(channel_hint, "加密账单"),
                    "is_encrypted": True,
                    "unlock_method": "none",
                    "message": dec_err or "该账单受密码保护，请填写密码或上传密码截图解锁",
                }
            assert led is not None
            saved = led.save_bill_document_state(
                source_type=source_type,
                channel=channel_hint,
                orig_filename=filename or work_filename or "未命名账单",
                file_format=probe.file_format,
                file_sha256=sha256,
                stored_path=stored_path,
                status="needs_password",
                is_encrypted=True,
                unlock_method="none",
                error_message=dec_err or "需要输入打开/解压密码",
                email_meta=email_meta,
                existing_doc_id=existing_doc_id,
            )
            if source_type == "mail_imap":
                send_webhook(
                    self.webhook_url,
                    title="life-hub 收到加密账单待解锁",
                    lines=[
                        f"文件：{saved['orig_filename']}",
                        "状态：原件已安全留档，等待输入打开密码或上传密码截图解锁。",
                    ],
                    event="life_hub.bill_needs_password",
                )
            return {
                "status": "needs_password",
                "document_id": int(saved["id"]),
                "filename": saved["orig_filename"],
                "channel": saved["channel"],
                "channel_label": PLATFORM_LABELS.get(saved["channel"], "加密账单"),
                "bill_period": saved.get("bill_period") or "",
                "rows_new": 0,
                "rows_dup": 0,
                "rows_cross_deduped": 0,
                "is_encrypted": True,
                "unlock_method": "none",
                "message": dec_err or "该账单受密码保护，请填写密码或粘贴密码截图解锁",
            }

        if matched_sid is not None and led is not None and not dry_run:
            led.touch_secret_used(matched_sid)

        # 提取 PDF 表格与文本（纯内存）
        pdf_text = ""
        pdf_tables: tuple[tuple[tuple[str, ...], ...], ...] = ()
        if inner_fmt == "pdf":
            try:
                pdf_content = extract_pdf_content(inner_bytes)
                pdf_text = pdf_content.full_text
                pdf_tables = pdf_content.pages_tables
            except BillDecryptError as exc:
                if dry_run:
                    return {"status": "parse_failed", "filename": filename, "channel": channel_hint, "message": str(exc)}
                assert led is not None
                saved = led.save_bill_document_state(
                    source_type=source_type,
                    channel=channel_hint,
                    orig_filename=filename or work_filename,
                    file_format=probe.file_format,
                    file_sha256=sha256,
                    stored_path=stored_path,
                    status="parse_failed",
                    is_encrypted=is_enc,
                    unlock_method=unlock_method,
                    error_message=str(exc),
                    email_meta=email_meta,
                    existing_doc_id=existing_doc_id,
                )
                return {
                    "status": "parse_failed",
                    "document_id": int(saved["id"]),
                    "filename": saved["orig_filename"],
                    "channel": saved["channel"],
                    "channel_label": PLATFORM_LABELS.get(saved["channel"], saved["channel"]),
                    "is_encrypted": is_enc,
                    "unlock_method": unlock_method,
                    "message": str(exc),
                }

        # 路由至纯函数解析器并执行 L0 硬核平
        try:
            batch, recon = parse_bill_payload(
                file_format=inner_fmt,
                raw_bytes=inner_bytes,
                filename=work_filename or filename,
                pdf_full_text=pdf_text,
                pdf_pages_tables=pdf_tables,
            )
        except BillParseError as exc:
            if dry_run:
                return {"status": "parse_failed", "filename": filename, "channel": exc.channel, "message": str(exc)}
            assert led is not None
            saved = led.save_bill_document_state(
                source_type=source_type,
                channel=exc.channel or channel_hint,
                orig_filename=filename or work_filename,
                file_format=probe.file_format,
                file_sha256=sha256,
                stored_path=stored_path,
                status="parse_failed",
                is_encrypted=is_enc,
                unlock_method=unlock_method,
                bill_period=exc.bill_period,
                parser_version=exc.parser_version,
                error_message=str(exc),
                email_meta=email_meta,
                existing_doc_id=existing_doc_id,
            )
            return {
                "status": "parse_failed",
                "document_id": int(saved["id"]),
                "filename": saved["orig_filename"],
                "channel": saved["channel"],
                "channel_label": PLATFORM_LABELS.get(saved["channel"], saved["channel"]),
                "bill_period": saved.get("bill_period") or "",
                "is_encrypted": is_enc,
                "unlock_method": unlock_method,
                "message": str(exc),
            }

        # L0 硬核平未通过 -> 拦截脏数据
        if not recon.ok:
            if dry_run:
                return {
                    "status": "reconcile_mismatch",
                    "filename": filename,
                    "channel": batch.channel,
                    "bill_period": batch.bill_period,
                    "reconcile_diff_yuan": recon.diff_yuan,
                    "message": recon.message,
                }
            assert led is not None
            saved = led.save_bill_document_state(
                source_type=source_type,
                channel=batch.channel,
                orig_filename=filename or work_filename,
                file_format=probe.file_format,
                file_sha256=sha256,
                stored_path=stored_path,
                status="reconcile_mismatch",
                is_encrypted=is_enc,
                unlock_method=unlock_method,
                bill_period=batch.bill_period,
                parser_version=batch.parser_version,
                opening_balance_yuan=batch.opening_balance_yuan,
                closing_balance_yuan=batch.closing_balance_yuan,
                statement_total_yuan=batch.statement_total_yuan,
                parsed_net_yuan=recon.parsed_net_yuan,
                reconcile_diff_yuan=recon.diff_yuan,
                rows_total=len(batch.transactions),
                error_message=recon.message,
                email_meta=email_meta,
                existing_doc_id=existing_doc_id,
            )
            send_webhook(
                self.webhook_url,
                title="life-hub 账单金额未核平（已拦截）",
                lines=[f"文件：{saved['orig_filename']}", f"详情：{recon.message}"],
                event="life_hub.bill_reconcile_mismatch",
            )
            return {
                "status": "reconcile_mismatch",
                "document_id": int(saved["id"]),
                "filename": saved["orig_filename"],
                "channel": batch.channel,
                "channel_label": PLATFORM_LABELS.get(batch.channel, batch.channel),
                "bill_period": batch.bill_period,
                "reconcile_diff_yuan": recon.diff_yuan,
                "is_encrypted": is_enc,
                "unlock_method": unlock_method,
                "message": recon.message,
            }

        if dry_run:
            return {
                "status": "ok",
                "dry_run": True,
                "filename": filename,
                "channel": batch.channel,
                "channel_label": PLATFORM_LABELS.get(batch.channel, batch.channel),
                "account_key": batch.account_key,
                "bill_period": batch.bill_period,
                "rows_new": len(batch.transactions),
                "reconcile_diff_yuan": recon.diff_yuan,
                "is_encrypted": is_enc,
                "unlock_method": unlock_method,
                "message": recon.message,
            }

        assert led is not None
        # 若为一次性密码解锁成功，信封加密保存解密后内层文件以便后续免密重解析
        envelope_path = ""
        if is_enc and unlock_method in {"manual_input", "vlm_screenshot"}:
            envelope_path = self._store_envelope(inner_fmt, inner_bytes, sha256=sha256)

        # 可选 AI 脱敏分类建议
        ai_suggestions: dict[int, tuple[str, str]] = {}
        if self.settings.statement_ai_classify and self.settings.deepseek_api_key:
            from lifehub.core.classify import classify_transaction

            active_rules = [r for r in led.rules() if r.get("enabled")]
            cat_names = [c["name"] for c in led.categories() if c.get("kind") == "expense"]
            unmatched: list[tuple[int, dict[str, Any]]] = []
            for idx, tx in enumerate(batch.transactions):
                if tx.direction != "expense" or tx.tx_kind == "fee":
                    continue
                probe_tx = {
                    "platform": tx.channel,
                    "tx_time": tx.tx_time,
                    "amount": tx.amount_yuan,
                    "summary": tx.summary,
                    "counterparty": tx.counterparty,
                    "item": tx.item,
                    "pay_method": tx.pay_method,
                }
                if classify_transaction(probe_tx, active_rules) is None:
                    unmatched.append(
                        (
                            idx,
                            {
                                "tx_date": tx.tx_time[:10],
                                "amount_yuan": tx.amount_yuan,
                                "merchant": tx.counterparty,
                                "pay_channel": tx.pay_channel,
                            },
                        )
                    )
            ai_suggestions = _suggest_categories_via_deepseek(self.settings, unmatched, cat_names)

        res = led.ingest_parsed_batch(
            batch,
            recon,
            source_type=source_type,
            orig_filename=filename or work_filename or f"{batch.channel}_{batch.bill_period}",
            file_format=probe.file_format,
            file_sha256=sha256,
            stored_path=stored_path,
            envelope_path=envelope_path,
            is_encrypted=is_enc,
            unlock_method=unlock_method,
            email_meta=email_meta,
            existing_doc_id=existing_doc_id,
            ai_suggestions=ai_suggestions,
        )

        # 若用户勾选保存为常用密码且解锁成功，安全写入加密密码簿
        if save_secret and matched_pwd and unlock_method in {"manual_input", "vlm_screenshot"}:
            try:
                self.save_secret_to_vault(
                    led,
                    password=matched_pwd,
                    label=secret_label or f"{batch.account_display_name}常用密码",
                    scope=secret_scope if secret_scope in {"account", "institution", "global"} else "account",
                    account_id=res["account_id"] if secret_scope == "account" else None,
                    institution=batch.institution,
                )
            except Exception as exc:
                logger.warning("保存常用密码到密码簿失败（账单已正常入账）：%s", exc)

        ch_label = PLATFORM_LABELS.get(batch.channel, batch.channel)
        msg = (
            f"已入账 {batch.account_display_name} {batch.bill_period}（新增 {res['rows_new']} 笔，"
            f"同源跳过 {res['rows_dup']} 笔，跨源消重 {res['rows_cross_deduped']} 笔，差额 {recon.diff_yuan:.2f} 元）"
        )
        if source_type == "mail_imap" and res["status"] == "imported":
            send_webhook(
                self.webhook_url,
                title="life-hub 新账单已自动入账",
                lines=[msg],
                event="life_hub.bill_imported",
            )
        return {
            "status": res["status"],
            "document_id": res["document_id"],
            "filename": filename or work_filename,
            "channel": batch.channel,
            "channel_label": ch_label,
            "bill_period": batch.bill_period,
            "rows_new": int(res["rows_new"]),
            "rows_dup": int(res["rows_dup"]),
            "rows_cross_deduped": int(res["rows_cross_deduped"]),
            "reconcile_diff_yuan": recon.diff_yuan,
            "is_encrypted": is_enc,
            "unlock_method": unlock_method,
            "message": msg,
        }

    def ingest_batch_upload(
        self,
        *,
        files: list[tuple[str, str, bytes]],
        passwords_map: dict[str, str] | None = None,
        password_images: list[tuple[str, str, bytes]] | None = None,
        save_secret: bool = False,
        secret_label: str = "",
    ) -> dict[str, Any]:
        """全渠道混合上传：同时支持账单文件 + 密码截图一次拖入，自动 VLM 提密配对试解。"""
        passwords_map = passwords_map or {}
        bill_files: list[tuple[str, str, bytes]] = []
        img_files: list[tuple[str, str, bytes]] = list(password_images or ())

        for fname, ctype, data in files:
            ext = Path(fname or "").suffix.lower()
            if ext in IMAGE_EXTS or (ctype or "").startswith("image/"):
                img_files.append((fname, ctype, data))
            else:
                bill_files.append((fname, ctype, data))

        vlm_cands: list[dict[str, Any]] = []
        vlm_warning = ""
        if img_files:
            try:
                vlm_cands = self.extract_passwords_from_images(img_files)
            except BillPipelineError as exc:
                vlm_warning = str(exc)

        if not bill_files:
            if img_files:
                # 若仅上传密码截图，自动尝试解锁当前队列中所有 needs_password 账单！
                return self._unlock_pending_with_candidates(vlm_cands, vlm_warning=vlm_warning, save_secret=save_secret, secret_label=secret_label)
            raise BillPipelineError("请至少选择一份账单文件")

        items: list[dict[str, Any]] = []
        global_pwds = [v for k, v in passwords_map.items() if k in {"*", "__default__", ""}]
        mgr = self._ledger_manager_provider() if self._ledger_manager_provider else None

        for fname, _ctype, data in bill_files:
            safe_name = Path(fname or "未命名").name
            # 兼容历史归档报表（统一收支报表_*.xlsx / AI复核包_*.zip）直接走热重导通路
            if mgr is not None and (
                (safe_name.startswith("统一收支报表_") and safe_name.lower().endswith(".xlsx"))
                or (safe_name.startswith("AI复核包_") and safe_name.lower().endswith(".zip"))
            ):
                try:
                    mgr.add_uploaded_file(safe_name, data, "archive")
                    sync_res = mgr.sync_from_archive(force=True)
                    items.append(
                        {
                            "status": "imported",
                            "document_id": None,
                            "filename": safe_name,
                            "channel": "archive_xlsx",
                            "channel_label": "历史归档报表",
                            "bill_period": "",
                            "rows_new": int(sync_res.get("rows_new") or 0),
                            "rows_dup": int(sync_res.get("rows_dup") or 0),
                            "rows_cross_deduped": 0,
                            "is_encrypted": False,
                            "unlock_method": "none",
                            "message": sync_res.get("message") or f"已热导入归档报表 {safe_name}",
                        }
                    )
                except Exception as exc:
                    items.append(
                        {
                            "status": "parse_failed",
                            "document_id": None,
                            "filename": safe_name,
                            "channel": "archive_xlsx",
                            "channel_label": "历史归档报表",
                            "bill_period": "",
                            "rows_new": 0,
                            "rows_dup": 0,
                            "rows_cross_deduped": 0,
                            "is_encrypted": False,
                            "unlock_method": "none",
                            "message": str(exc),
                        }
                    )
                continue

            file_pwds = [passwords_map[safe_name]] if safe_name in passwords_map else []
            if fname in passwords_map and passwords_map[fname] not in file_pwds:
                file_pwds.append(passwords_map[fname])
            file_pwds.extend(global_pwds)
            res = self.ingest_file(
                data,
                filename=safe_name,
                source_type="web_upload",
                explicit_passwords=file_pwds,
                vlm_candidates=vlm_cands,
                save_secret=save_secret,
                secret_label=secret_label,
            )
            items.append(res)

        imported = sum(1 for x in items if x["status"] == "imported")
        needs_pwd = sum(1 for x in items if x["status"] == "needs_password")
        dups = sum(1 for x in items if x["status"] == "duplicate")
        failed = sum(1 for x in items if x["status"] in {"parse_failed", "reconcile_mismatch"})
        summary = f"处理 {len(items)} 份账单：入账 {imported} 份"
        if needs_pwd:
            summary += f"，待解锁 {needs_pwd} 份"
        if dups:
            summary += f"，已导入跳过 {dups} 份"
        if failed:
            summary += f"，异常 {failed} 份"
        if vlm_cands:
            summary += f"（已从截图提取 {len(vlm_cands)} 个密码候选）"
        if vlm_warning:
            summary += f"；截图识别提示：{vlm_warning}"
        return {
            "imported_count": imported,
            "needs_password_count": needs_pwd,
            "duplicate_count": dups,
            "failed_count": failed,
            "extracted_password_count": len(vlm_cands),
            "summary": summary,
            "items": items,
        }

    def _unlock_pending_with_candidates(
        self,
        vlm_cands: list[dict[str, Any]],
        *,
        vlm_warning: str = "",
        save_secret: bool = False,
        secret_label: str = "",
    ) -> dict[str, Any]:
        led = self._ledger_provider()
        if led is None:
            raise BillPipelineError("本地账本未连接")
        if vlm_warning and not vlm_cands:
            raise BillPipelineError(vlm_warning)
        if not vlm_cands:
            raise BillPipelineError("未能从上传的截图中识别出账单密码，请核对截图或手动输入")
        pending = led.list_bill_documents(status="needs_password", limit=50)
        if not pending:
            return {
                "imported_count": 0,
                "needs_password_count": 0,
                "duplicate_count": 0,
                "failed_count": 0,
                "extracted_password_count": len(vlm_cands),
                "summary": f"已从截图提取 {len(vlm_cands)} 个密码候选，当前队列暂无待解锁账单",
                "items": [],
            }
        items: list[dict[str, Any]] = []
        for doc in pending:
            p = Path(str(doc.get("stored_path") or ""))
            if not p.is_file():
                continue
            r = self.ingest_file(
                p.read_bytes(),
                filename=doc.get("orig_filename") or p.name,
                source_type=doc.get("source_type") or "web_upload",
                vlm_candidates=vlm_cands,
                save_secret=save_secret,
                secret_label=secret_label,
                existing_doc_id=int(doc["id"]),
                existing_stored_path=str(p),
            )
            items.append(r)
        imported = sum(1 for x in items if x["status"] == "imported")
        needs_pwd = sum(1 for x in items if x["status"] == "needs_password")
        return {
            "imported_count": imported,
            "needs_password_count": needs_pwd,
            "duplicate_count": 0,
            "failed_count": sum(1 for x in items if x["status"] in {"parse_failed", "reconcile_mismatch"}),
            "extracted_password_count": len(vlm_cands),
            "summary": f"已用截图密码自动尝试解锁：成功入账 {imported} 份，仍待解锁 {needs_pwd} 份",
            "items": items,
        }

    def unlock_document(
        self,
        doc_id: int,
        *,
        password: str | None = None,
        password_image: tuple[str, str, bytes] | None = None,
        save_to_vault: bool = False,
        secret_label: str = "",
        secret_scope: str = "account",
    ) -> dict[str, Any]:
        """解锁单份待处理加密账单（支持手填密码或上传密码截图）。"""
        led = self._ledger_provider()
        if led is None:
            raise BillPipelineError("本地账本未连接")
        doc = led.get_bill_document(doc_id)
        if doc is None:
            raise BillPipelineError(f"账单 #{doc_id} 不存在")
        if self.settings.demo:
            # 演示模式模拟解锁体验
            pwd = (password or "").strip()
            if not pwd and password_image is None:
                raise BillPipelineError("请输入解锁密码或上传密码截图")
            with led.lock:
                led.conn.execute(
                    "UPDATE bill_documents SET status='imported', unlock_method=?, error_message='', "
                    "rows_total=6, rows_new=6, reconcile_diff_yuan=0.0 WHERE id=?",
                    ("vlm_screenshot" if password_image else "manual_input", int(doc_id)),
                )
                led.conn.commit()
            return {
                "status": "imported",
                "document_id": int(doc_id),
                "filename": doc.get("orig_filename") or "",
                "channel": doc.get("channel") or "bank_debit",
                "channel_label": PLATFORM_LABELS.get(doc.get("channel") or "", doc.get("channel") or ""),
                "bill_period": doc.get("bill_period") or "",
                "rows_new": 6,
                "rows_dup": 0,
                "rows_cross_deduped": 1,
                "reconcile_diff_yuan": 0.0,
                "is_encrypted": True,
                "unlock_method": "vlm_screenshot" if password_image else "manual_input",
                "message": "演示模式：已解锁并核平入账（示例 6 笔）",
            }

        stored = Path(str(doc.get("stored_path") or ""))
        if not stored.is_file():
            raise BillPipelineError(f"账单 #{doc_id} 原件缺失：{stored}")

        vlm_cands: list[dict[str, Any]] = []
        if password_image is not None:
            vlm_cands = self.extract_passwords_from_images([password_image])
            if not vlm_cands and not (password or "").strip():
                raise BillPipelineError("未能从截图中识别出密码，请手动输入密码重试")

        explicit = [password.strip()] if (password and password.strip()) else []
        if not explicit and not vlm_cands:
            raise BillPipelineError("请输入密码或上传密码截图")

        return self.ingest_file(
            stored.read_bytes(),
            filename=doc.get("orig_filename") or stored.name,
            source_type=doc.get("source_type") or "web_upload",
            explicit_passwords=explicit,
            vlm_candidates=vlm_cands,
            save_secret=save_to_vault,
            secret_label=secret_label,
            secret_scope=secret_scope,
            existing_doc_id=int(doc_id),
            existing_stored_path=str(stored),
        )

    def reparse_document(self, doc_id: int) -> dict[str, Any]:
        """从不可变原件库或信封快照无损重解析某份账单（不动人工修订）。"""
        led = self._ledger_provider()
        if led is None:
            raise BillPipelineError("本地账本未连接")
        doc = led.get_bill_document(doc_id)
        if doc is None:
            raise BillPipelineError(f"账单 #{doc_id} 不存在")
        if self.settings.demo:
            return {
                "status": "imported",
                "document_id": int(doc_id),
                "filename": doc.get("orig_filename") or "",
                "channel": doc.get("channel") or "",
                "channel_label": PLATFORM_LABELS.get(doc.get("channel") or "", doc.get("channel") or ""),
                "bill_period": doc.get("bill_period") or "",
                "rows_new": 0,
                "rows_dup": 0,
                "rows_cross_deduped": 0,
                "reconcile_diff_yuan": doc.get("reconcile_diff_yuan"),
                "is_encrypted": bool(doc.get("is_encrypted")),
                "unlock_method": doc.get("unlock_method") or "none",
                "message": "演示模式账单无需重新解析",
            }

        # 优先尝试服务端信封加密快照（一次性随机密码文件免二次输密）
        env_path = str(doc.get("envelope_path") or "")
        if env_path:
            loaded = self._load_envelope(env_path, sha256=str(doc["file_sha256"]))
            if loaded is not None:
                inner_fmt, inner_bytes = loaded
                pdf_text = ""
                pdf_tables: tuple[tuple[tuple[str, ...], ...], ...] = ()
                if inner_fmt == "pdf":
                    pc = extract_pdf_content(inner_bytes)
                    pdf_text, pdf_tables = pc.full_text, pc.pages_tables
                batch, recon = parse_bill_payload(
                    file_format=inner_fmt,
                    raw_bytes=inner_bytes,
                    filename=doc.get("orig_filename") or "",
                    pdf_full_text=pdf_text,
                    pdf_pages_tables=pdf_tables,
                )
                if not recon.ok:
                    raise BillPipelineError(recon.message)
                res = led.ingest_parsed_batch(
                    batch,
                    recon,
                    source_type=doc.get("source_type") or "web_upload",
                    orig_filename=doc.get("orig_filename") or "",
                    file_format=doc.get("file_format") or inner_fmt,
                    file_sha256=doc["file_sha256"],
                    stored_path=doc.get("stored_path") or "",
                    envelope_path=env_path,
                    is_encrypted=bool(doc.get("is_encrypted")),
                    unlock_method=doc.get("unlock_method") or "envelope",
                    existing_doc_id=int(doc_id),
                )
                return {
                    "status": res["status"],
                    "document_id": int(doc_id),
                    "filename": doc.get("orig_filename") or "",
                    "channel": batch.channel,
                    "channel_label": PLATFORM_LABELS.get(batch.channel, batch.channel),
                    "bill_period": batch.bill_period,
                    "rows_new": int(res["rows_new"]),
                    "rows_dup": int(res["rows_dup"]),
                    "rows_cross_deduped": int(res["rows_cross_deduped"]),
                    "reconcile_diff_yuan": recon.diff_yuan,
                    "is_encrypted": bool(doc.get("is_encrypted")),
                    "unlock_method": doc.get("unlock_method") or "envelope",
                    "message": f"已从信封快照无损重解析 {doc.get('orig_filename') or ''}",
                }

        stored = Path(str(doc.get("stored_path") or ""))
        if not stored.is_file():
            raise BillPipelineError(f"账单 #{doc_id} 原件文件缺失：{stored}")
        return self.ingest_file(
            stored.read_bytes(),
            filename=doc.get("orig_filename") or stored.name,
            source_type=doc.get("source_type") or "web_upload",
            existing_doc_id=int(doc_id),
            existing_stored_path=str(stored),
        )

    def sync_imap(self, *, trigger: str = "manual", dry_run: bool = False) -> dict[str, Any]:
        """执行 IMAP 增量拉取（同时支持招行/工行 HTML 邮件与加密 PDF/ZIP 附件）。"""
        if not self._run_lock.acquire(blocking=False):
            raise BillPipelineError("当前已有账单同步任务正在运行，请稍候")

        started_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
        led = self._ledger_provider()
        if led is None and not dry_run:
            self._run_lock.release()
            raise BillPipelineError("本地账本未连接（未配置 LIFEHUB_LEDGER_DB）")

        try:
            fetcher = self._build_fetcher()
            prev_state = led.get_sync_state(self.mailbox_key) if led is not None else None
            last_uid = int(prev_state["last_uid"]) if prev_state and prev_state.get("last_uid") else 0
            known_uv = prev_state.get("uidvalidity") if prev_state else None

            batch = fetcher.fetch_new(last_uid=last_uid, known_uidvalidity=known_uv)

            statements_new = 0
            statements_failed = 0
            tx_inserted = 0
            tx_deduped = 0
            needs_pwd = 0
            details: list[dict[str, Any]] = []

            for item in batch.emails:
                r = self.ingest_file(
                    item.raw_bytes,
                    filename=f"mail_{item.uid}.eml",
                    source_type="mail_imap",
                    dry_run=dry_run,
                    require_recognized=False,
                )
                details.append({"uid": item.uid, **r})
                st = r.get("status")
                if st in {"imported", "ok"}:
                    statements_new += 1
                    tx_inserted += int(r.get("rows_new") or 0)
                    tx_deduped += int(r.get("rows_cross_deduped") or 0)
                elif st == "needs_password":
                    needs_pwd += 1
                elif st in {"parse_failed", "reconcile_mismatch"}:
                    statements_failed += 1

            finished_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
            run_status = "ok" if statements_failed == 0 else ("partial" if (statements_new > 0 or needs_pwd > 0) else "error")
            summary = f"扫描 {len(batch.emails)} 封新邮件：入账 {statements_new} 份（{tx_inserted} 笔，消重 {tx_deduped} 笔）"
            if needs_pwd:
                summary += f"，待解锁 {needs_pwd} 份"
            if statements_failed:
                summary += f"，异常 {statements_failed} 份"

            if not dry_run and led is not None:
                led.upsert_sync_state(
                    self.mailbox_key,
                    uidvalidity=batch.uidvalidity,
                    last_uid=batch.last_uid,
                    last_sync_at=finished_at,
                    last_status=run_status,
                    last_error="",
                )
                led.record_sync_run(
                    started_at=started_at,
                    finished_at=finished_at,
                    trigger=trigger,
                    emails_scanned=len(batch.emails),
                    statements_new=statements_new,
                    statements_failed=statements_failed,
                    tx_inserted=tx_inserted,
                    tx_deduped=tx_deduped,
                    status=run_status,
                    summary=summary,
                )
            return {
                "status": run_status,
                "dry_run": dry_run,
                "emails_scanned": len(batch.emails),
                "statements_new": statements_new,
                "statements_failed": statements_failed,
                "tx_inserted": tx_inserted,
                "tx_deduped": tx_deduped,
                "summary": summary,
                "details": details,
            }
        except (MailFetchError, BillPipelineError) as exc:
            finished_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
            if not dry_run and led is not None:
                prev_state = led.get_sync_state(self.mailbox_key)
                led.upsert_sync_state(
                    self.mailbox_key,
                    uidvalidity=prev_state.get("uidvalidity") if prev_state else None,
                    last_uid=int(prev_state["last_uid"]) if prev_state and prev_state.get("last_uid") else 0,
                    last_sync_at=finished_at,
                    last_status="error",
                    last_error=str(exc)[:500],
                )
                led.record_sync_run(
                    started_at=started_at,
                    finished_at=finished_at,
                    trigger=trigger,
                    status="error",
                    summary=str(exc)[:500],
                )
            raise BillPipelineError(str(exc)) from exc
        finally:
            self._run_lock.release()
