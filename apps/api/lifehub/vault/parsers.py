# -*- coding: utf-8 -*-
"""文档解析器：纯标准库文本抽取（含 PDF 兜底）、确定性结构化提取与分块。"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import zlib
from pathlib import Path
from typing import Any

PARSER_VERSION = "v1"

_TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".yaml", ".yml", ".json", ".csv", ".tsv", ".log"}

# ---------------------------------------------------------------- Text & PDF extraction


def _decode_text_bytes(data: bytes) -> str:
    if not data:
        return ""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _unescape_pdf_literal(raw: bytes) -> str:
    """解码 PDF 字面字符串中的转义序列。"""
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == 0x5C and i + 1 < n:  # backslash
            nxt = raw[i + 1]
            mapping = {
                ord("n"): 0x0A,
                ord("r"): 0x0D,
                ord("t"): 0x09,
                ord("b"): 0x08,
                ord("f"): 0x0C,
                ord("("): ord("("),
                ord(")"): ord(")"),
                ord("\\"): ord("\\"),
            }
            if nxt in mapping:
                out.append(mapping[nxt])
                i += 2
                continue
            if nxt in (0x0A, 0x0D):  # line continuation
                i += 2
                if nxt == 0x0D and i < n and raw[i] == 0x0A:
                    i += 1
                continue
            if 0x30 <= nxt <= 0x37:  # octal \ddd
                oct_digits = bytes([nxt])
                j = i + 2
                while j < n and len(oct_digits) < 3 and 0x30 <= raw[j] <= 0x37:
                    oct_digits += bytes([raw[j]])
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                i = j
                continue
            out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1

    b = bytes(out)
    if b.startswith(b"\xfe\xff"):
        return b[2:].decode("utf-16-be", errors="ignore")
    if b.startswith(b"\xff\xfe"):
        return b[2:].decode("utf-16-le", errors="ignore")
    for enc in ("utf-8", "gb18030", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", errors="ignore")


def _decode_pdf_hex(hex_bytes: bytes) -> str:
    cleaned = re.sub(rb"\s+", b"", hex_bytes)
    if not cleaned:
        return ""
    if len(cleaned) % 2 == 1:
        cleaned += b"0"
    try:
        raw = bytes.fromhex(cleaned.decode("ascii"))
    except ValueError:
        return ""
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="ignore")
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16-le", errors="ignore")
    for enc in ("utf-8", "utf-16-be", "gb18030", "latin-1"):
        try:
            text = raw.decode(enc)
            if any(c.isprintable() and not c.isspace() for c in text):
                return text
        except UnicodeDecodeError:
            continue
    return ""


def _extract_pdf_strings_from_stream(stream_bytes: bytes) -> list[str]:
    """从单个 PDF 内容流提取 Tj / TJ 字面字符串与十六进制字符串。"""
    parts: list[str] = []

    # 匹配 (...) Tj 或 (...) ' 或 (...) "
    for m in re.finditer(rb"\((?:\\.|[^\\()])*\)\s*(?:Tj|'|\")", stream_bytes):
        inner = m.group(0)
        end_paren = inner.rfind(b")")
        if end_paren > 1:
            txt = _unescape_pdf_literal(inner[1:end_paren]).strip()
            if txt:
                parts.append(txt)

    # 匹配 [...] TJ 数组
    for m in re.finditer(rb"\[(.*?)\]\s*TJ", stream_bytes, flags=re.DOTALL):
        arr = m.group(1)
        segs: list[str] = []
        for tok in re.finditer(rb"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>", arr):
            raw_tok = tok.group(0)
            if raw_tok.startswith(b"("):
                segs.append(_unescape_pdf_literal(raw_tok[1:-1]))
            else:
                segs.append(_decode_pdf_hex(raw_tok[1:-1]))
        joined = "".join(segs).strip()
        if joined:
            parts.append(joined)

    # 匹配 <...> Tj
    for m in re.finditer(rb"<([0-9A-Fa-f\s]+)>\s*Tj", stream_bytes):
        txt = _decode_pdf_hex(m.group(1)).strip()
        if txt:
            parts.append(txt)

    return parts


def _extract_pdf_pure_python(data: bytes) -> str:
    """纯 Python 标准库 PDF 文本兜底解析（支持 FlateDecode 流与未压缩字面文本，不抛异常）。"""
    if not data:
        return ""
    fragments: list[str] = []

    # 1. 解析 stream ... endstream 块（尝试 zlib 解压）
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\n?endstream", data, flags=re.DOTALL):
        raw_stream = m.group(1)
        candidates = [raw_stream]
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                decompressed = zlib.decompress(raw_stream, wbits)
                if decompressed:
                    candidates.insert(0, decompressed)
                    break
            except zlib.error:
                continue
        for cand in candidates:
            extracted = _extract_pdf_strings_from_stream(cand)
            if extracted:
                fragments.extend(extracted)
                break

    # 2. 若未在 stream 中找到，再直接扫描整份文档中的 Tj/TJ 表达式
    if not fragments:
        fragments.extend(_extract_pdf_strings_from_stream(data))

    # 3. 兜底提取可读文本片段（防止极简非标 PDF 返回空串）
    if not fragments:
        for m in re.finditer(rb"\((?:\\.|[^\\()]){2,200}\)", data):
            txt = _unescape_pdf_literal(m.group(0)[1:-1]).strip()
            if txt and not txt.startswith(("PDF-", "D:")):
                fragments.append(txt)

    # 去重保序并拼接
    deduped: list[str] = []
    seen: set[str] = set()
    for f in fragments:
        cleaned = re.sub(r"\s+", " ", f).strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            deduped.append(cleaned)
    return "\n".join(deduped).strip()


def _extract_pdf_text(data: bytes) -> str:
    pdftotext_bin = shutil.which("pdftotext")
    if pdftotext_bin:
        try:
            proc = subprocess.run(
                [pdftotext_bin, "-", "-"],
                input=data,
                capture_output=True,
                timeout=15,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout:
                txt = _decode_text_bytes(proc.stdout).strip()
                if txt:
                    return txt
        except Exception:
            pass
    try:
        return _extract_pdf_pure_python(data)
    except Exception:
        return ""


def extract_text(filename: str, data: bytes) -> str:
    """根据文件扩展名提取纯文本；支持 txt/md/yaml/yml/json/csv 与 pdf。"""
    ext = Path(filename or "").suffix.lower()
    if ext == ".pdf":
        return _extract_pdf_text(data)
    if ext in _TEXT_EXTENSIONS or ext == "":
        text = _decode_text_bytes(data)
        if ext == ".json":
            try:
                parsed = json.loads(text)
                return json.dumps(parsed, ensure_ascii=False, indent=2)
            except Exception:
                return text
        return text
    # 其余未知扩展名也尽力按文本解码，不抛异常
    return _decode_text_bytes(data)


# ---------------------------------------------------------------- Structured extraction


_DATE_RE = re.compile(
    r"(?<!\d)(20\d{2})\s*[-/年.]\s*(\d{1,2})\s*[-/月.]\s*(\d{1,2})(?:日)?(?!\d)"
)


def _normalize_date(year: str, month: str, day: str) -> str | None:
    try:
        y, m, d = int(year), int(month), int(day)
        if 1990 <= y <= 2100 and 1 <= m <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{m:02d}-{d:02d}"
    except ValueError:
        pass
    return None


def _extract_dates(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for m in _DATE_RE.finditer(text or ""):
        norm = _normalize_date(m.group(1), m.group(2), m.group(3))
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


# 成人常见体检指标配置：(key, label, unit, low_bound, high_bound, ref_range_str, patterns)
_HEALTH_METRIC_SPECS: tuple[tuple[str, str, str, float | None, float | None, str, tuple[str, ...]], ...] = (
    (
        "fasting_glucose",
        "空腹血糖",
        "mmol/L",
        3.9,
        6.1,
        "3.9-6.1 mmol/L",
        (
            r"(?:空腹血糖|血糖(?:（空腹）|\(空腹\))?|Fasting\s*Glucose|FBG|GLU)\s*(?:\([^)]{0,20}\)|（[^）]{0,20}）)?\s*[:：=]?\s*(\d{1,2}(?:\.\d{1,2})?)",
        ),
    ),
    (
        "total_cholesterol",
        "总胆固醇",
        "mmol/L",
        2.8,
        5.2,
        "2.8-5.2 mmol/L",
        (
            r"(?:总胆固醇|Total\s*Cholesterol|TC)\s*(?:\([^)]{0,20}\)|（[^）]{0,20}）)?\s*[:：=]?\s*(\d{1,2}(?:\.\d{1,2})?)",
        ),
    ),
    (
        "triglycerides",
        "甘油三酯",
        "mmol/L",
        0.4,
        1.7,
        "0.4-1.7 mmol/L",
        (
            r"(?:甘油三酯|三酰甘油|Triglycerides|TG)\s*(?:\([^)]{0,20}\)|（[^）]{0,20}）)?\s*[:：=]?\s*(\d{1,2}(?:\.\d{1,2})?)",
        ),
    ),
    (
        "ldl_c",
        "低密度脂蛋白",
        "mmol/L",
        1.0,
        3.4,
        "<=3.4 mmol/L",
        (
            r"(?:低密度脂蛋白胆固醇|低密度脂蛋白|LDL-C|LDL)\s*(?:\([^)]{0,20}\)|（[^）]{0,20}）)?\s*[:：=]?\s*(\d{1,2}(?:\.\d{1,2})?)",
        ),
    ),
    (
        "hdl_c",
        "高密度脂蛋白",
        "mmol/L",
        1.0,
        None,
        ">=1.0 mmol/L",
        (
            r"(?:高密度脂蛋白胆固醇|高密度脂蛋白|HDL-C|HDL)\s*(?:\([^)]{0,20}\)|（[^）]{0,20}）)?\s*[:：=]?\s*(\d{1,2}(?:\.\d{1,2})?)",
        ),
    ),
    (
        "uric_acid",
        "尿酸",
        "umol/L",
        150.0,
        420.0,
        "150-420 umol/L",
        (
            r"(?:血尿酸|尿酸|Uric\s*Acid|UA)\s*(?:\([^)]{0,20}\)|（[^）]{0,20}）)?\s*[:：=]?\s*(\d{2,4}(?:\.\d{1,2})?)",
        ),
    ),
    (
        "alt",
        "谷丙转氨酶",
        "U/L",
        0.0,
        40.0,
        "0-40 U/L",
        (
            r"(?:谷丙转氨酶|丙氨酸氨基转移酶|ALT)\s*(?:\([^)]{0,20}\)|（[^）]{0,20}）)?\s*[:：=]?\s*(\d{1,4}(?:\.\d{1,2})?)",
        ),
    ),
    (
        "systolic_bp",
        "收缩压",
        "mmHg",
        90.0,
        139.0,
        "90-139 mmHg",
        (
            r"(?:收缩压|高压|SBP)\s*(?:\([^)]{0,20}\)|（[^）]{0,20}）)?\s*[:：=]?\s*(\d{2,3}(?:\.\d{1})?)",
        ),
    ),
    (
        "diastolic_bp",
        "舒张压",
        "mmHg",
        60.0,
        89.0,
        "60-89 mmHg",
        (
            r"(?:舒张压|低压|DBP)\s*(?:\([^)]{0,20}\)|（[^）]{0,20}）)?\s*[:：=]?\s*(\d{2,3}(?:\.\d{1})?)",
        ),
    ),
    (
        "bmi",
        "BMI",
        "kg/m2",
        18.5,
        23.9,
        "18.5-23.9 kg/m2",
        (
            r"(?:体重指数|体质指数|BMI)\s*(?:\([^)]{0,20}\)|（[^）]{0,20}）)?\s*[:：=]?\s*(\d{2}(?:\.\d{1,2})?)",
        ),
    ),
)

_COMBINED_BP_RE = re.compile(
    r"(?:收缩压\s*/\s*舒张压|血压|BP)\s*(?:\([^)]{0,20}\)|（[^）]{0,20}）)?\s*[:：=]?\s*(\d{2,3})\s*/\s*(\d{2,3})\s*(?:mmHg)?",
    re.IGNORECASE,
)


def _flag_value(val: float, low: float | None, high: float | None) -> str:
    if low is not None and val < low:
        return "low"
    if high is not None and val > high:
        return "high"
    return "normal"


def _extract_health_structured(text: str) -> dict[str, Any]:
    metrics_by_key: dict[str, dict[str, Any]] = {}

    # 先识别合并血压写法（如 "血压: 120/78 mmHg" 或 "收缩压/舒张压: 120/78"）
    bp_match = _COMBINED_BP_RE.search(text)
    if bp_match:
        sbp_val = float(bp_match.group(1))
        dbp_val = float(bp_match.group(2))
        metrics_by_key["systolic_bp"] = {
            "key": "systolic_bp",
            "label": "收缩压",
            "value": round(sbp_val, 2),
            "unit": "mmHg",
            "flag": _flag_value(sbp_val, 90.0, 139.0),
            "ref_range": "90-139 mmHg",
        }
        metrics_by_key["diastolic_bp"] = {
            "key": "diastolic_bp",
            "label": "舒张压",
            "value": round(dbp_val, 2),
            "unit": "mmHg",
            "flag": _flag_value(dbp_val, 60.0, 89.0),
            "ref_range": "60-89 mmHg",
        }

    for key, label, unit, low, high, ref_range, patterns in _HEALTH_METRIC_SPECS:
        if key in metrics_by_key:
            continue
        for pat in patterns:
            m = re.search(pat, text, flags=re.IGNORECASE)
            if m:
                try:
                    val = round(float(m.group(1)), 2)
                except ValueError:
                    continue
                metrics_by_key[key] = {
                    "key": key,
                    "label": label,
                    "value": val,
                    "unit": unit,
                    "flag": _flag_value(val, low, high),
                    "ref_range": ref_range,
                }
                break

    # 按标准声明顺序输出
    ordered_keys = [spec[0] for spec in _HEALTH_METRIC_SPECS]
    metrics = [metrics_by_key[k] for k in ordered_keys if k in metrics_by_key]
    abnormal = [m for m in metrics if m["flag"] != "normal"]
    dates = _extract_dates(text)
    report_date = dates[0] if dates else None

    return {
        "domain": "health",
        "report_date": report_date,
        "dates": dates,
        "metrics": metrics,
        "abnormal_count": len(abnormal),
        "abnormal_keys": [m["key"] for m in abnormal],
    }


def _parse_yuan_amount(num_str: str, unit_str: str | None) -> float | None:
    try:
        val = float(num_str.replace(",", ""))
    except ValueError:
        return None
    u = (unit_str or "").strip()
    if "万" in u:
        val *= 10000.0
    elif "千" in u:
        val *= 1000.0
    return round(val, 2)


def _extract_labeled_amount(text: str, labels: str) -> float | None:
    pat = rf"(?:{labels})\s*[:：=]?\s*[¥￥]?\s*(\d[\d,]*(?:\.\d{{1,2}})?)\s*(万元|万|千元|元|CNY|RMB)?"
    m = re.search(pat, text, flags=re.IGNORECASE)
    if not m:
        return None
    return _parse_yuan_amount(m.group(1), m.group(2))


def _extract_labeled_date(text: str, labels: str) -> str | None:
    pat = rf"(?:{labels})\s*[:：=]?\s*(20\d{{2}})\s*[-/年.]\s*(\d{{1,2}})\s*[-/月.]\s*(\d{{1,2}})(?:日)?"
    m = re.search(pat, text)
    if not m:
        return None
    return _normalize_date(m.group(1), m.group(2), m.group(3))


def _extract_insurance_structured(text: str) -> dict[str, Any]:
    policy_name: str | None = None
    m_name = re.search(
        r"(?:保单名称|产品名称|险种名称|保险名称)\s*[:：=]\s*([^\n\r]{2,80})",
        text,
    )
    if m_name:
        policy_name = m_name.group(1).strip().strip("《》\"'")
    else:
        for line in text.splitlines():
            s = line.strip().lstrip("#").strip()
            if s:
                policy_name = s[:80]
                break

    coverage_yuan = _extract_labeled_amount(text, r"基本保额|保障额度|保额|总保额|保险金额")
    annual_premium_yuan = _extract_labeled_amount(text, r"年缴保费|年交保费|首年保费|年保费|保费")
    deductible_yuan = _extract_labeled_amount(text, r"年免赔额|免赔额|起付线")
    effective_date = _extract_labeled_date(text, r"生效日期|起保日期|合同生效日|保障起期")
    renewal_date = _extract_labeled_date(text, r"续保日期|下次缴费日|缴费日期|到期日期|保障止期|终止日期")

    waiting_days: int | None = None
    m_wait = re.search(r"等待期\s*[:：=]?\s*(\d{1,3})\s*(?:天|日)", text)
    if m_wait:
        waiting_days = int(m_wait.group(1))

    highlights: list[str] = []
    m_hl = re.search(r"(?:保障亮点|核心责任|保障内容|特别约定)\s*[:：]\s*([^\n\r]+)", text)
    if m_hl:
        for seg in re.split(r"[、;；，,]+", m_hl.group(1)):
            s = seg.strip()
            if s and s not in highlights:
                highlights.append(s)
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(("-", "*", "•")) and len(s) > 3:
            item = s.lstrip("-*• ").strip()
            if item and item not in highlights:
                highlights.append(item[:100])
        if len(highlights) >= 8:
            break

    dates = _extract_dates(text)
    return {
        "domain": "insurance",
        "policy_name": policy_name,
        "coverage_yuan": coverage_yuan,
        "annual_premium_yuan": annual_premium_yuan,
        "effective_date": effective_date,
        "renewal_date": renewal_date,
        "waiting_days": waiting_days,
        "deductible_yuan": deductible_yuan,
        "highlights": highlights[:8],
        "dates": dates,
        "metrics": [],
    }


_GENERAL_AMOUNT_RE = re.compile(
    r"(?:([¥￥]|CNY|RMB)\s*(\d[\d,]*(?:\.\d{1,2})?)\s*(万元|万|元)?|"
    r"(\d[\d,]*(?:\.\d{1,2})?)\s*(万元|元(?:/[月年])?))",
    re.IGNORECASE,
)


def _extract_general_structured(domain: str, text: str) -> dict[str, Any]:
    lines = [ln.strip().lstrip("#").strip() for ln in text.splitlines() if ln.strip()]
    summary_lines = [ln[:140] for ln in lines[:8]]
    dates = _extract_dates(text)

    amounts: list[dict[str, Any]] = []
    seen_raw: set[str] = set()
    for m in _GENERAL_AMOUNT_RE.finditer(text or ""):
        raw = m.group(0).strip()
        if raw in seen_raw:
            continue
        seen_raw.add(raw)
        if m.group(2):
            val = _parse_yuan_amount(m.group(2), m.group(3))
        else:
            val = _parse_yuan_amount(m.group(4), m.group(5))
        if val is not None:
            amounts.append({"raw": raw, "value_yuan": val})
        if len(amounts) >= 20:
            break

    return {
        "domain": domain,
        "summary_lines": summary_lines,
        "dates": dates,
        "amounts": amounts,
        "metrics": [],
    }


def extract_structured(domain: str, text: str) -> dict[str, Any]:
    """按文档域执行确定性结构化抽取。"""
    norm_domain = (domain or "general").strip().lower()
    if norm_domain == "health":
        return _extract_health_structured(text or "")
    if norm_domain == "insurance":
        return _extract_insurance_structured(text or "")
    return _extract_general_structured(norm_domain, text or "")


def build_document_summary(domain: str, filename: str, text: str, structured: dict[str, Any]) -> str:
    """生成简明文档摘要，便于列表页与 Agent 快速浏览。"""
    norm_domain = (domain or "general").strip().lower()
    if norm_domain == "health":
        metrics = structured.get("metrics") or []
        abnormal = [m for m in metrics if m.get("flag") != "normal"]
        if metrics:
            ab_desc = (
                "；异常：" + "、".join(f"{m['label']} {m['value']}{m['unit']}({m['flag']})" for m in abnormal[:4])
                if abnormal
                else "；已抽取指标均在常规参考区间"
            )
            return f"体检报告抽取 {len(metrics)} 项指标{ab_desc}"
    elif norm_domain == "insurance":
        parts = []
        if structured.get("policy_name"):
            parts.append(str(structured["policy_name"]))
        if structured.get("coverage_yuan") is not None:
            parts.append(f"保额 {structured['coverage_yuan']:,.0f} 元")
        if structured.get("annual_premium_yuan") is not None:
            parts.append(f"年保费 {structured['annual_premium_yuan']:,.0f} 元")
        if structured.get("renewal_date"):
            parts.append(f"续保 {structured['renewal_date']}")
        if parts:
            return "｜".join(parts)

    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if lines:
        joined = " / ".join(lines[:3])
        return joined[:180]
    return f"{filename}（无可用文本内容）"


def chunk_text(text: str, max_chars: int = 600) -> list[str]:
    """按段落/行优先切分文本为不超过 max_chars 的语义块。"""
    limit = max(64, int(max_chars))
    cleaned = (text or "").replace("\r\n", "\n").strip()
    if not cleaned:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", cleaned) if p.strip()]
    chunks: list[str] = []
    buf = ""

    def _flush() -> None:
        nonlocal buf
        if buf.strip():
            chunks.append(buf.strip())
        buf = ""

    for para in paragraphs:
        if len(para) <= limit:
            if not buf:
                buf = para
            elif len(buf) + 2 + len(para) <= limit:
                buf = f"{buf}\n\n{para}"
            else:
                _flush()
                buf = para
            continue

        # 段落超长时按行切分
        _flush()
        for line in para.splitlines():
            line = line.strip()
            if not line:
                continue
            if len(line) <= limit:
                if not buf:
                    buf = line
                elif len(buf) + 1 + len(line) <= limit:
                    buf = f"{buf}\n{line}"
                else:
                    _flush()
                    buf = line
            else:
                _flush()
                for i in range(0, len(line), limit):
                    seg = line[i : i + limit].strip()
                    if seg:
                        chunks.append(seg)
        _flush()

    _flush()
    return chunks
