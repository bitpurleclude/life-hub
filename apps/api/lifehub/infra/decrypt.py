# -*- coding: utf-8 -*-
"""加密账单探测与内存解密网关：支持 PDF(pypdf+pdfplumber)、AES/ZipCrypto ZIP(pyzipper) 与 EML 嵌套附件。

所有密码尝试与解密均在内存完成，不向磁盘写入临时明文文件。
"""
from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import pdfplumber
import pypdf
import pyzipper

MAX_UNZIP_BYTES = 50 * 1024 * 1024
MAX_PASSWORD_ATTEMPTS = 15
ALLOWED_INNER_EXTS = (".xlsx", ".csv", ".pdf", ".xls", ".html", ".htm")


class BillDecryptError(RuntimeError):
    """账单解密或格式探针失败异常。"""


@dataclass(frozen=True)
class EncryptionProbe:
    file_format: str                  # pdf / zip / xlsx / csv / eml / html / unknown
    is_encrypted: bool
    inner_format: str = ""
    inner_filename: str = ""
    detail: str = ""


@dataclass(frozen=True)
class PdfContent:
    full_text: str
    pages_text: tuple[str, ...] = ()
    pages_tables: tuple[tuple[tuple[str, ...], ...], ...] = ()


@dataclass(frozen=True)
class DecryptResult:
    ok: bool
    decrypted_bytes: bytes = b""
    inner_filename: str = ""
    inner_format: str = ""
    matched_password: str | None = None
    attempts: int = 0
    error: str = ""


def _guess_format_by_magic_and_name(raw_bytes: bytes, filename: str = "") -> str:
    ext = Path(filename or "").suffix.lower()
    head = raw_bytes[:16]
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06"):
        if ext == ".xlsx":
            return "xlsx"
        # 探测 ZIP 内容判断是 xlsx 还是普通 zip 归档
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
                names = set(zf.namelist())
                if "xl/workbook.xml" in names:
                    return "xlsx"
        except Exception:
            pass
        return "zip"
    if ext == ".eml":
        return "eml"
    if ext in {".html", ".htm"}:
        return "html"
    if ext == ".csv":
        return "csv"
    if ext == ".pdf":
        return "pdf"
    if ext == ".zip":
        return "zip"
    if ext == ".xlsx":
        return "xlsx"
    stripped = raw_bytes[:512].lstrip().lower()
    if stripped.startswith((b"<!doctype", b"<html", b"<table", b"<div")):
        return "html"
    if b"from:" in stripped and (b"subject:" in stripped or b"mime-version:" in stripped):
        return "eml"
    return "csv" if ext == "" and b"," in raw_bytes[:2048] else "unknown"


def _pick_zip_member(infos: list[zipfile.ZipInfo]) -> zipfile.ZipInfo | None:
    candidates = [
        info
        for info in infos
        if not info.is_dir()
        and not info.filename.startswith("__MACOSX/")
        and not Path(info.filename).name.startswith("._")
    ]
    if not candidates:
        return None
    for ext in ALLOWED_INNER_EXTS:
        for info in candidates:
            if info.filename.lower().endswith(ext):
                return info
    return candidates[0]


def probe_encryption(raw_bytes: bytes, *, filename: str = "") -> EncryptionProbe:
    """探测账单文件的实际格式及是否受密码保护。"""
    fmt = _guess_format_by_magic_and_name(raw_bytes, filename)
    if fmt == "pdf":
        try:
            reader = pypdf.PdfReader(io.BytesIO(raw_bytes))
            if not reader.is_encrypted:
                return EncryptionProbe(file_format="pdf", is_encrypted=False)
            # 某些 PDF 仅设了权限锁（空打开密码），先尝试空密码
            try:
                res = reader.decrypt("")
                if int(res) > 0:
                    return EncryptionProbe(file_format="pdf", is_encrypted=False, detail="owner_only_lock")
            except Exception:
                pass
            return EncryptionProbe(file_format="pdf", is_encrypted=True, detail="pdf_password_required")
        except Exception as exc:
            return EncryptionProbe(file_format="pdf", is_encrypted=False, detail=f"pdf_probe_warn:{exc}")

    if fmt == "zip":
        try:
            with pyzipper.AESZipFile(io.BytesIO(raw_bytes)) as zf:
                infos = zf.infolist()
                member = _pick_zip_member(infos)
                if member is None:
                    return EncryptionProbe(file_format="zip", is_encrypted=False, detail="empty_zip")
                inner_name = Path(member.filename).name
                inner_ext = Path(inner_name).suffix.lower().lstrip(".")
                encrypted = bool(member.flag_bits & 0x1)
                return EncryptionProbe(
                    file_format="zip",
                    is_encrypted=encrypted,
                    inner_format=inner_ext,
                    inner_filename=inner_name,
                    detail="zip_password_required" if encrypted else "",
                )
        except Exception as exc:
            return EncryptionProbe(file_format="zip", is_encrypted=False, detail=f"zip_probe_warn:{exc}")

    return EncryptionProbe(file_format=fmt, is_encrypted=False)


def _dedup_passwords(passwords: Iterable[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for p in passwords:
        if p is None:
            continue
        s = str(p).strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
        if len(out) >= MAX_PASSWORD_ATTEMPTS:
            break
    return out


def decrypt_pdf_bytes(raw_bytes: bytes, passwords: Iterable[str] = ()) -> DecryptResult:
    """在内存中尝试解密 PDF 并输出无密 PDF 字节流（供后续表格解析或信封留档）。"""
    try:
        reader = pypdf.PdfReader(io.BytesIO(raw_bytes))
    except Exception as exc:
        return DecryptResult(ok=False, error=f"无效 PDF 文件：{exc}")

    if not reader.is_encrypted:
        return DecryptResult(ok=True, decrypted_bytes=raw_bytes, inner_format="pdf")

    # 先试空密码（仅权限锁）
    try:
        if int(reader.decrypt("")) > 0:
            return DecryptResult(ok=True, decrypted_bytes=_rewrite_decrypted_pdf(reader), inner_format="pdf")
    except Exception:
        pass

    cands = _dedup_passwords(passwords)
    if not cands:
        return DecryptResult(ok=False, attempts=0, error="该 PDF 受密码保护，请提供打开密码或密码截图")

    attempts = 0
    for pwd in cands:
        attempts += 1
        try:
            r = pypdf.PdfReader(io.BytesIO(raw_bytes))
            status = r.decrypt(pwd)
            if int(status) > 0:
                # 触发读取首页确保真正解开
                _ = len(r.pages)
                return DecryptResult(
                    ok=True,
                    decrypted_bytes=_rewrite_decrypted_pdf(r),
                    inner_format="pdf",
                    matched_password=pwd,
                    attempts=attempts,
                )
        except Exception:
            continue

    return DecryptResult(ok=False, attempts=attempts, error="PDF 密码不正确，请核对后重试")


def _rewrite_decrypted_pdf(reader: pypdf.PdfReader) -> bytes:
    writer = pypdf.PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def decrypt_zip_bytes(raw_bytes: bytes, passwords: Iterable[str] = ()) -> DecryptResult:
    """在内存中尝试解压加密或未加密的 ZIP（支持微信/支付宝 AES-256 与 ZipCrypto），提取主账单文件。"""
    try:
        with pyzipper.AESZipFile(io.BytesIO(raw_bytes)) as zf:
            member = _pick_zip_member(zf.infolist())
            if member is None:
                return DecryptResult(ok=False, error="压缩包内未找到账单文件")
            if member.file_size > MAX_UNZIP_BYTES:
                return DecryptResult(ok=False, error=f"压缩包内文件过大（超过 {MAX_UNZIP_BYTES // (1024 * 1024)}MB 限制）")
            inner_name = Path(member.filename).name
            inner_fmt = Path(inner_name).suffix.lower().lstrip(".")
            encrypted = bool(member.flag_bits & 0x1)

            if not encrypted:
                data = zf.read(member.filename)
                if len(data) > MAX_UNZIP_BYTES:
                    return DecryptResult(ok=False, error="解压后文件超过大小限制")
                return DecryptResult(
                    ok=True,
                    decrypted_bytes=data,
                    inner_filename=inner_name,
                    inner_format=inner_fmt or _guess_format_by_magic_and_name(data, inner_name),
                )

            cands = _dedup_passwords(passwords)
            if not cands:
                return DecryptResult(
                    ok=False,
                    inner_filename=inner_name,
                    inner_format=inner_fmt,
                    attempts=0,
                    error="该压缩包受密码保护，请提供解压密码或密码截图",
                )

            attempts = 0
            for pwd in cands:
                attempts += 1
                try:
                    data = zf.read(member.filename, pwd=pwd.encode("utf-8"))
                    if len(data) > MAX_UNZIP_BYTES:
                        return DecryptResult(ok=False, attempts=attempts, error="解压后文件超过大小限制")
                    return DecryptResult(
                        ok=True,
                        decrypted_bytes=data,
                        inner_filename=inner_name,
                        inner_format=inner_fmt or _guess_format_by_magic_and_name(data, inner_name),
                        matched_password=pwd,
                        attempts=attempts,
                    )
                except Exception:
                    continue
            return DecryptResult(
                ok=False,
                inner_filename=inner_name,
                inner_format=inner_fmt,
                attempts=attempts,
                error="压缩包解压密码不正确，请核对后重试",
            )
    except zipfile.BadZipFile as exc:
        return DecryptResult(ok=False, error=f"无效 ZIP 文件：{exc}")
    except Exception as exc:
        return DecryptResult(ok=False, error=f"读取压缩包失败：{exc}")


def extract_pdf_content(pdf_bytes: bytes) -> PdfContent:
    """使用 pdfplumber 从已解密 PDF 字节流中提取逐页纯文本与规范化二维表格。"""
    pages_text: list[str] = []
    pages_tables: list[tuple[tuple[str, ...], ...]] = []
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for page in pdf.pages:
                txt = (page.extract_text() or "").strip()
                pages_text.append(txt)
                raw_tables = page.extract_tables() or []
                norm_rows: list[tuple[str, ...]] = []
                for tbl in raw_tables:
                    for row in tbl or []:
                        cleaned = tuple(" ".join(str(c or "").split()) for c in row)
                        if any(cleaned):
                            norm_rows.append(cleaned)
                pages_tables.append(tuple(norm_rows))
    except Exception as exc:
        raise BillDecryptError(f"解析 PDF 页面与表格失败：{exc}") from exc

    return PdfContent(
        full_text="\n".join(t for t in pages_text if t).strip(),
        pages_text=tuple(pages_text),
        pages_tables=tuple(pages_tables),
    )
