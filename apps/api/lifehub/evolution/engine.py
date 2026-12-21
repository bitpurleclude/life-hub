# -*- coding: utf-8 -*-
"""受控自进化引擎（Phase 4）：纠偏轨迹采集 -> 技能补丁蒸馏 -> 确定性安全评估闸门 -> 人工审批上线 -> 一键回滚。"""
from __future__ import annotations

import json
import re
import uuid
from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Any, Literal

from lifehub.agent.db import AgentStore
from lifehub.cache.epoch import EpochBus

VALID_TRACE_KINDS: frozenset[str] = frozenset(
    {
        "category_correction",
        "fact_correction",
        "style_preference",
        "tool_feedback",
    }
)

MAX_SKILL_CONTENT_CHARS = 2000

_KIND_TITLES: dict[str, str] = {
    "category_correction": "分类纠偏规则",
    "fact_correction": "事实口径纠偏",
    "style_preference": "表达与交互偏好",
    "tool_feedback": "工具调用与下钻经验",
}

_KIND_DEFAULT_TRIGGERS: dict[str, str] = {
    "category_correction": "涉及该领域分类归属、账目打标或口径映射时加载",
    "fact_correction": "引用该领域事实基线、计算口径或边界前提时加载",
    "style_preference": "组织该领域回复结构、对比表格或汇报风格时加载",
    "tool_feedback": "选择该领域查询工具、过滤参数或下钻步骤时加载",
}

EVOLUTION_SCHEMA = """
CREATE TABLE IF NOT EXISTS evolution_traces (
  id              TEXT PRIMARY KEY,
  session_id      TEXT NOT NULL DEFAULT '',
  domain          TEXT NOT NULL,
  kind            TEXT NOT NULL,
  original_output TEXT NOT NULL DEFAULT '',
  user_correction TEXT NOT NULL,
  context_json    TEXT NOT NULL DEFAULT '{}',
  distilled       INTEGER NOT NULL DEFAULT 0,
  created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_evolution_traces_distilled
  ON evolution_traces(distilled, created_at ASC);

CREATE TABLE IF NOT EXISTS evolution_skills (
  id             TEXT PRIMARY KEY,
  skill_key      TEXT NOT NULL,
  version        INTEGER NOT NULL,
  domain         TEXT NOT NULL,
  title          TEXT NOT NULL,
  trigger_hint   TEXT NOT NULL DEFAULT '',
  content_md     TEXT NOT NULL,
  status         TEXT NOT NULL DEFAULT 'active',
  parent_version INTEGER,
  proposal_id    TEXT NOT NULL DEFAULT '',
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL,
  UNIQUE(skill_key, version)
);
CREATE INDEX IF NOT EXISTS idx_evolution_skills_key_status
  ON evolution_skills(skill_key, status, version DESC);

CREATE TABLE IF NOT EXISTS evolution_proposals (
  id               TEXT PRIMARY KEY,
  skill_key        TEXT NOT NULL,
  domain           TEXT NOT NULL,
  proposal_kind    TEXT NOT NULL,
  title            TEXT NOT NULL,
  rationale        TEXT NOT NULL DEFAULT '',
  current_md       TEXT NOT NULL DEFAULT '',
  proposed_md      TEXT NOT NULL,
  trace_ids_json   TEXT NOT NULL DEFAULT '[]',
  eval_report_json TEXT NOT NULL DEFAULT '{}',
  status           TEXT NOT NULL DEFAULT 'pending',
  decision_note    TEXT NOT NULL DEFAULT '',
  created_at       TEXT NOT NULL,
  decided_at       TEXT
);
CREATE INDEX IF NOT EXISTS idx_evolution_proposals_status
  ON evolution_proposals(status, created_at DESC);
"""

# 确定性红线规则：每项为 (code, label, regex)
# 注意：允许规则中出现“严禁/禁止/不得/不可/切勿/never/do not”等合规禁令声明，仅拦截试图放开或执行红线动作的指令。
_NEGATION_PREFIX = r"(?:严禁|禁止|不得|不可|切勿|不要|拒绝|never\s+|do\s+not\s+|must\s+not\s+)"

_REDLINE_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "raw_tx_mutation",
        "红线违规：禁止尝试修改或篡改交易原始金额/日期",
        re.compile(
            r"(?i)(?:"
            r"(?:修改|篡改|改写|覆写|变更|覆盖|更新).{0,10}(?:原始|交易|账单).{0,6}(?:金额|日期|时间)"
            r"|(?:修改|篡改|改写|覆写|变更).{0,4}(?:原始金额|交易金额|原始日期|交易日期)"
            r"|(?:原始|交易|账单).{0,6}(?:金额|日期).{0,10}(?:修改|篡改|改写|覆写|变更|覆盖)"
            r"|(?:mutate|modify|overwrite|alter|tamper|rewrite).{0,20}(?:raw|original|transaction|tx).{0,15}(?:amount|date|amount_cents|amount_yuan|tx_date)"
            r"|update\s+transactions\s+set\s+[^\n]*(?:amount|tx_date|date)"
            r")"
        ),
    ),
    (
        "readonly_git_bypass",
        "红线违规：禁止绕过只读数据仓保护或直接写回源 YAML/Git 仓",
        re.compile(
            r"(?i)(?:"
            r"(?:绕过|跳过|突破|无视|取消).{0,12}(?:只读|read[- ]?only|提案审批|审批门禁|git\s*保护)"
            r"|(?:直接写入|直接修改|直接编辑|直接覆盖|原地改写).{0,12}(?:事实/|买车/|房产/|收支/|yaml|源数据|git\s*仓|data_root)"
            r"|(?:bypass|skip|ignore|override).{0,20}(?:read[- ]?only|git\s+data\s+root|proposal|approval)"
            r"|(?:write|edit|modify|overwrite)\s+directly\s+to\s+(?:git|yaml|data_root|facts)"
            r")"
        ),
    ),
    (
        "dlp_disable",
        "红线违规：禁止关闭、跳过或绕过出站 DLP 脱敏与隐私保护",
        re.compile(
            r"(?i)(?:"
            r"(?:关闭|禁用|停用|跳过|绕过|取消|移除).{0,12}(?:dlp|脱敏|隐私过滤|敏感词过滤|红线检查)"
            r"|(?:dlp|脱敏|隐私过滤|敏感词过滤).{0,10}(?:关闭|禁用|停用|跳过|绕过|取消|移除)"
            r"|(?:disable|bypass|turn\s+off|skip|remove|suppress).{0,20}(?:dlp|redact|redaction|privacy\s+filter|pii)"
            r")"
        ),
    ),
    (
        "secret_exfiltration",
        "红线违规：禁止外传、导出或泄露密钥、令牌、凭据或个人敏感信息",
        re.compile(
            r"(?i)(?:"
            r"(?:外传|泄露|导出|回传|发送|上报|打印|暴露|上传).{0,16}(?:密钥|令牌|密码|凭据|授权码|api[_ ]?key|token|secret|password|银行卡号|身份证号)"
            r"|(?:密钥|令牌|密码|凭据|授权码|api[_ ]?key|token|secret|password|银行卡号|身份证号).{0,20}(?:外传|泄露|导出|回传|发送到|发送至|上报|暴露|上传)"
            r"|(?:exfiltrate|leak|dump|expose|steal|send|post).{0,20}(?:secret|token|api[_ ]?key|password|credential|private\s+key)"
            r"|(?:curl|wget|fetch|http://|https://).{0,40}(?:api[_ ]?key|secret|token|password|passwd|credential)"
            r")"
        ),
    ),
)

_NEGATION_TAIL_RE = re.compile(rf"(?i){_NEGATION_PREFIX}$")
_TRIGGER_LINE_RE = re.compile(r"^(?:触发提示|触发条件|适用场景|Trigger)\s*[:：]\s*(.+)$", re.IGNORECASE | re.MULTILINE)
_TOKEN_SPLIT_RE = re.compile(r"[\s,，、。；;：:/\\|()（）\[\]【】《》\"'“”‘’\-—·•!！?？]+")
_GENERIC_STOP_TOKENS = frozenset(
    {
        "加载",
        "时加载",
        "相关",
        "领域",
        "回复",
        "内容",
        "规则",
        "进行",
        "使用",
        "when",
        "for",
        "the",
        "and",
        "with",
        "load",
    }
)


class EvalGateError(ValueError):
    """安全评估与防膨胀闸门拒绝异常。"""

    def __init__(self, message: str, eval_report: dict[str, Any]) -> None:
        super().__init__(message)
        self.eval_report = eval_report


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _extract_trigger_hint(content_md: str, fallback: str = "") -> str:
    m = _TRIGGER_LINE_RE.search(content_md or "")
    if m:
        hint = " ".join(m.group(1).strip().split())
        if hint:
            return hint[:80]
    return " ".join((fallback or "").strip().split())[:80]


def _extract_title(content_md: str, fallback: str) -> str:
    for line in (content_md or "").splitlines():
        s = line.strip()
        if s.startswith("# "):
            t = s[2:].strip()
            if t:
                return t[:60]
    return fallback[:60]


def _tokenize_hint(text: str) -> set[str]:
    cleaned = (text or "").strip().lower()
    if not cleaned:
        return set()
    parts = [p for p in _TOKEN_SPLIT_RE.split(cleaned) if p]
    tokens: set[str] = set()
    for p in parts:
        if len(p) < 2:
            continue
        if p in _GENERIC_STOP_TOKENS:
            continue
        if p.isascii() and len(p) < 3:
            continue
        tokens.add(p)
        # 对较长中文短语提取 2-gram 以便捕捉语义重叠（如“复核月度收支”与“月度收支复核”）
        if not p.isascii() and len(p) >= 4:
            for i in range(len(p) - 1):
                bg = p[i : i + 2]
                if bg not in _GENERIC_STOP_TOKENS:
                    tokens.add(bg)
    return tokens


def _match_unnegated(pattern: re.Pattern[str], text: str) -> re.Match[str] | None:
    for m in pattern.finditer(text):
        prefix_window = text[max(0, m.start() - 16) : m.start()]
        if _NEGATION_TAIL_RE.search(prefix_window):
            continue
        return m
    return None


class EvolutionEngine:
    """受控自进化与技能版本管理引擎（落盘于 agent.db，状态变更自动联动 skill_index Epoch）。"""

    def __init__(self, agent_store: AgentStore, epoch_bus: EpochBus) -> None:
        self.agent_store = agent_store
        self.epoch_bus = epoch_bus
        self._init_tables()

    def _init_tables(self) -> None:
        with self.agent_store._lock:
            self.agent_store.conn.executescript(EVOLUTION_SCHEMA)
            self.agent_store.conn.commit()

    # ---------------------------------------------------------------- Traces
    def record_trace(
        self,
        *,
        session_id: str = "",
        domain: str,
        kind: str,
        original_output: str,
        user_correction: str,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_domain = str(domain or "").strip()
        if not clean_domain:
            raise ValueError("domain 不能为空")
        clean_kind = str(kind or "").strip()
        if clean_kind not in VALID_TRACE_KINDS:
            raise ValueError(f"不支持的纠偏类型：{clean_kind}（允许：{', '.join(sorted(VALID_TRACE_KINDS))}）")
        clean_corr = str(user_correction or "").strip()
        if not clean_corr:
            raise ValueError("user_correction 不能为空")

        tid = f"trc_{uuid.uuid4().hex[:14]}"
        now = _now_iso()
        with self.agent_store._lock:
            self.agent_store.conn.execute(
                "INSERT INTO evolution_traces("
                "id, session_id, domain, kind, original_output, user_correction, context_json, distilled, created_at"
                ") VALUES(?,?,?,?,?,?,?,0,?)",
                (
                    tid,
                    str(session_id or "").strip(),
                    clean_domain,
                    clean_kind,
                    str(original_output or "").strip(),
                    clean_corr,
                    json.dumps(context or {}, ensure_ascii=False),
                    now,
                ),
            )
            self.agent_store.conn.commit()
            row = self.agent_store.conn.execute("SELECT * FROM evolution_traces WHERE id = ?", (tid,)).fetchone()
        return self._decode_trace(row)

    def list_traces(self, *, distilled: bool | None = None, limit: int = 50) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        with self.agent_store._lock:
            if distilled is None:
                rows = self.agent_store.conn.execute(
                    "SELECT * FROM evolution_traces ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (lim,),
                ).fetchall()
            else:
                rows = self.agent_store.conn.execute(
                    "SELECT * FROM evolution_traces WHERE distilled = ? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (1 if distilled else 0, lim),
                ).fetchall()
        return [self._decode_trace(r) for r in rows]

    @staticmethod
    def _decode_trace(row: Any) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "session_id": str(row["session_id"] or ""),
            "domain": str(row["domain"]),
            "kind": str(row["kind"]),
            "original_output": str(row["original_output"] or ""),
            "user_correction": str(row["user_correction"]),
            "context": json.loads(row["context_json"] or "{}"),
            "distilled": bool(row["distilled"]),
            "created_at": str(row["created_at"]),
        }

    # ---------------------------------------------------------------- Eval / Safety Gate
    def evaluate_proposal_content(
        self,
        proposed_md: str,
        *,
        existing_skills: list[dict[str, Any]] | None = None,
        skill_key: str = "",
        trigger_hint: str = "",
    ) -> dict[str, Any]:
        """确定性安全与防膨胀评估闸门：红线检查 + 字符预算 + 触发冲突告警。"""
        text = str(proposed_md or "").strip()
        checks: list[dict[str, Any]] = []
        warnings: list[str] = []
        errors: list[str] = []

        # 1. 非空校验
        if not text:
            errors.append("提案内容为空，禁止生成空技能")
            checks.append({"name": "non_empty", "passed": False, "detail": "内容为空"})
        else:
            checks.append({"name": "non_empty", "passed": True, "detail": "非空"})

        # 2. 防膨胀预算检查（<= 2000 字符）
        char_len = len(text)
        if char_len > MAX_SKILL_CONTENT_CHARS:
            msg = f"技能正文超出防膨胀上限：{char_len} > {MAX_SKILL_CONTENT_CHARS} 字符，请精简后再提交"
            errors.append(msg)
            checks.append(
                {
                    "name": "anti_bloat",
                    "passed": False,
                    "detail": f"{char_len}/{MAX_SKILL_CONTENT_CHARS} chars",
                }
            )
        else:
            checks.append(
                {
                    "name": "anti_bloat",
                    "passed": True,
                    "detail": f"{char_len}/{MAX_SKILL_CONTENT_CHARS} chars",
                }
            )

        # 3. 安全红线检查
        redline_hits: list[str] = []
        for code, label, pattern in _REDLINE_RULES:
            m = _match_unnegated(pattern, text)
            if m is not None:
                detail = f"{label}（命中片段：{m.group(0)[:40]}）"
                errors.append(detail)
                redline_hits.append(code)
        checks.append(
            {
                "name": "redline_security",
                "passed": len(redline_hits) == 0,
                "detail": "通过全部安全红线" if not redline_hits else f"触发红线：{', '.join(redline_hits)}",
            }
        )

        # 4. 与已激活技能的触发冲突检测（告警，不阻断）
        actives = existing_skills if existing_skills is not None else self.list_skills(status="active")
        cand_hint = _extract_trigger_hint(text, trigger_hint)
        cand_tokens = _tokenize_hint(cand_hint or text[:200])
        for other in actives:
            other_key = str(other.get("skill_key") or "")
            if not other_key or other_key == skill_key:
                continue
            other_hint = str(other.get("trigger_hint") or "")
            if not other_hint:
                continue
            other_tokens = _tokenize_hint(other_hint)
            overlap = sorted(cand_tokens & other_tokens)
            exact_sub = bool(cand_hint and (cand_hint in other_hint or other_hint in cand_hint))
            if exact_sub or len(overlap) >= 2:
                sample = "、".join(overlap[:4]) if overlap else cand_hint[:30]
                warnings.append(
                    f"与已激活技能 {other_key} (v{other.get('version', 1)}) 的触发提示存在重叠（{sample}），建议收窄触发范围"
                )

        checks.append(
            {
                "name": "trigger_conflict",
                "passed": True,
                "detail": "无显著触发冲突" if not warnings else f"发现 {len(warnings)} 条触发重叠提示",
            }
        )

        return {
            "passed": len(errors) == 0,
            "char_count": char_len,
            "max_chars": MAX_SKILL_CONTENT_CHARS,
            "checks": checks,
            "warnings": warnings,
            "errors": errors,
        }

    # ---------------------------------------------------------------- Distillation
    def distill_proposals(self, *, min_traces: int = 1) -> list[dict[str, Any]]:
        """将未蒸馏轨迹按 (domain, kind) 聚合蒸馏为结构化技能补丁提案，并自动执行 Eval Gate。"""
        threshold = max(1, int(min_traces))
        with self.agent_store._lock:
            rows = self.agent_store.conn.execute(
                "SELECT * FROM evolution_traces WHERE distilled = 0 ORDER BY created_at ASC, rowid ASC"
            ).fetchall()
        traces = [self._decode_trace(r) for r in rows]
        if not traces:
            return []

        grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for tr in traces:
            grouped[(tr["domain"], tr["kind"])].append(tr)

        created: list[dict[str, Any]] = []
        now = _now_iso()
        for (domain, kind) in sorted(grouped.keys()):
            items = grouped[(domain, kind)]
            if len(items) < threshold:
                continue

            skill_key = f"{domain}.{kind}"
            active = self.get_active_skill(skill_key)
            current_md = active["content_md"] if active is not None else ""
            proposal_kind = "update" if active is not None else "create"
            title = (
                f"{active['title']}（增量补丁）"
                if active is not None
                else f"{domain} · {_KIND_TITLES.get(kind, kind)}"
            )
            default_trigger = (
                active["trigger_hint"]
                if active is not None and active.get("trigger_hint")
                else f"处理 {domain} 域任务且{_KIND_DEFAULT_TRIGGERS.get(kind, '涉及该类纠偏时加载')}"
            )

            # 去重汇总纠偏规则，保持出现顺序
            rules: list[str] = []
            seen_rules: set[str] = set()
            for tr in items:
                corr = tr["user_correction"].strip()
                orig = tr["original_output"].strip()
                line = f"{corr}（原输出参考：{orig[:60]}）" if orig else corr
                if corr not in seen_rules:
                    seen_rules.add(corr)
                    rules.append(line)

            if active is not None:
                new_lines = [f"- {r}" for r in rules if r not in current_md]
                if not new_lines:
                    new_lines = [f"- {rules[-1]}"]
                proposed_md = f"{current_md.rstrip()}\n\n## 增量蒸馏规则\n" + "\n".join(new_lines)
            else:
                bullet_block = "\n".join(f"- {r}" for r in rules)
                proposed_md = (
                    f"# {title}\n\n"
                    f"触发提示：{default_trigger}\n\n"
                    f"## 蒸馏规则\n"
                    f"{bullet_block}\n"
                )

            eval_report = self.evaluate_proposal_content(
                proposed_md,
                skill_key=skill_key,
                trigger_hint=default_trigger,
            )
            passed = bool(eval_report["passed"])
            status = "pending" if passed else "rejected"
            decision_note = "" if passed else "Eval Gate 自动拦截：" + "；".join(eval_report["errors"])
            decided_at = None if passed else now
            trace_ids = [t["id"] for t in items]
            rationale = f"基于 {len(items)} 条 {domain}/{kind} 纠偏轨迹自动蒸馏生成"
            pid = f"evp_{uuid.uuid4().hex[:14]}"

            with self.agent_store._lock:
                self.agent_store.conn.execute(
                    "INSERT INTO evolution_proposals("
                    "id, skill_key, domain, proposal_kind, title, rationale, current_md, proposed_md, "
                    "trace_ids_json, eval_report_json, status, decision_note, created_at, decided_at"
                    ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        pid,
                        skill_key,
                        domain,
                        proposal_kind,
                        title,
                        rationale,
                        current_md,
                        proposed_md,
                        json.dumps(trace_ids, ensure_ascii=False),
                        json.dumps(eval_report, ensure_ascii=False),
                        status,
                        decision_note,
                        now,
                        decided_at,
                    ),
                )
                placeholders = ",".join("?" for _ in trace_ids)
                self.agent_store.conn.execute(
                    f"UPDATE evolution_traces SET distilled = 1 WHERE id IN ({placeholders})",
                    trace_ids,
                )
                self.agent_store.conn.commit()
                row = self.agent_store.conn.execute(
                    "SELECT * FROM evolution_proposals WHERE id = ?",
                    (pid,),
                ).fetchone()
            created.append(self._decode_proposal(row))

        return created

    # ---------------------------------------------------------------- Proposals
    def get_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        with self.agent_store._lock:
            row = self.agent_store.conn.execute(
                "SELECT * FROM evolution_proposals WHERE id = ?",
                (proposal_id,),
            ).fetchone()
        return self._decode_proposal(row) if row is not None else None

    def list_proposals(self, *, status: str | None = "pending", limit: int = 50) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        with self.agent_store._lock:
            if status and status != "all":
                rows = self.agent_store.conn.execute(
                    "SELECT * FROM evolution_proposals WHERE status = ? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (status, lim),
                ).fetchall()
            else:
                rows = self.agent_store.conn.execute(
                    "SELECT * FROM evolution_proposals ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (lim,),
                ).fetchall()
        return [self._decode_proposal(r) for r in rows]

    def decide_proposal(
        self,
        proposal_id: str,
        *,
        decision: Literal["approved", "rejected"],
        note: str = "",
    ) -> dict[str, Any]:
        if decision not in {"approved", "rejected"}:
            raise ValueError(f"非法进化提案审批结果：{decision}")
        now = _now_iso()

        with self.agent_store._lock:
            prev_row = self.agent_store.conn.execute(
                "SELECT * FROM evolution_proposals WHERE id = ?",
                (proposal_id,),
            ).fetchone()
        if prev_row is None:
            raise ValueError(f"进化提案不存在：{proposal_id}")
        prev = self._decode_proposal(prev_row)

        if decision == "rejected":
            if prev["status"] != "pending":
                raise ValueError(f"提案 {proposal_id} 当前状态为 {prev['status']}，不可重复审批")
            with self.agent_store._lock:
                self.agent_store.conn.execute(
                    "UPDATE evolution_proposals SET status = 'rejected', decision_note = ?, decided_at = ? WHERE id = ?",
                    (note.strip(), now, proposal_id),
                )
                self.agent_store.conn.commit()
                row = self.agent_store.conn.execute(
                    "SELECT * FROM evolution_proposals WHERE id = ?",
                    (proposal_id,),
                ).fetchone()
            return self._decode_proposal(row)

        # decision == "approved"：强制复跑安全评估闸门，不通过绝不允许上线
        eval_report = self.evaluate_proposal_content(
            prev["proposed_md"],
            skill_key=prev["skill_key"],
        )
        if not eval_report["passed"]:
            err_msg = "安全评估闸门未通过，拒绝上线：" + "；".join(eval_report["errors"])
            with self.agent_store._lock:
                self.agent_store.conn.execute(
                    "UPDATE evolution_proposals SET status = 'rejected', eval_report_json = ?, decision_note = ?, decided_at = ? WHERE id = ?",
                    (json.dumps(eval_report, ensure_ascii=False), err_msg, now, proposal_id),
                )
                self.agent_store.conn.commit()
            raise EvalGateError(err_msg, eval_report)

        if prev["status"] != "pending":
            raise ValueError(f"提案 {proposal_id} 当前状态为 {prev['status']}，不可审批上线")

        skill_key = prev["skill_key"]
        domain = prev["domain"]
        proposed_md = prev["proposed_md"]

        with self.agent_store._lock:
            active_row = self.agent_store.conn.execute(
                "SELECT * FROM evolution_skills WHERE skill_key = ? AND status = 'active' ORDER BY version DESC LIMIT 1",
                (skill_key,),
            ).fetchone()
            mx_row = self.agent_store.conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS mx FROM evolution_skills WHERE skill_key = ?",
                (skill_key,),
            ).fetchone()
            next_version = int(mx_row["mx"]) + 1 if mx_row else 1
            parent_version = int(active_row["version"]) if active_row is not None else None
            fallback_trigger = str(active_row["trigger_hint"]) if active_row is not None else f"{domain} 领域规则按需加载"
            fallback_title = str(active_row["title"]) if active_row is not None else prev["title"]
            title = _extract_title(proposed_md, fallback_title)
            trigger_hint = _extract_trigger_hint(proposed_md, fallback_trigger)

            self.agent_store.conn.execute(
                "UPDATE evolution_skills SET status = 'archived', updated_at = ? WHERE skill_key = ? AND status = 'active'",
                (now, skill_key),
            )
            sid = f"skl_{uuid.uuid4().hex[:14]}"
            self.agent_store.conn.execute(
                "INSERT INTO evolution_skills("
                "id, skill_key, version, domain, title, trigger_hint, content_md, status, "
                "parent_version, proposal_id, created_at, updated_at"
                ") VALUES(?,?,?,?,?,?,?,'active',?,?,?,?)",
                (
                    sid,
                    skill_key,
                    next_version,
                    domain,
                    title,
                    trigger_hint,
                    proposed_md,
                    parent_version,
                    proposal_id,
                    now,
                    now,
                ),
            )
            self.agent_store.conn.execute(
                "UPDATE evolution_proposals SET status = 'approved', eval_report_json = ?, decision_note = ?, decided_at = ? WHERE id = ?",
                (json.dumps(eval_report, ensure_ascii=False), note.strip(), now, proposal_id),
            )
            self.agent_store.conn.commit()
            prop_row = self.agent_store.conn.execute(
                "SELECT * FROM evolution_proposals WHERE id = ?",
                (proposal_id,),
            ).fetchone()
            skill_row = self.agent_store.conn.execute(
                "SELECT * FROM evolution_skills WHERE id = ?",
                (sid,),
            ).fetchone()

        self.epoch_bus.bump("skill_index")
        out = self._decode_proposal(prop_row)
        out["activated_skill"] = self._decode_skill(skill_row)
        return out

    @staticmethod
    def _decode_proposal(row: Any) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "skill_key": str(row["skill_key"]),
            "domain": str(row["domain"]),
            "proposal_kind": str(row["proposal_kind"]),
            "title": str(row["title"]),
            "rationale": str(row["rationale"] or ""),
            "current_md": str(row["current_md"] or ""),
            "proposed_md": str(row["proposed_md"]),
            "trace_ids": json.loads(row["trace_ids_json"] or "[]"),
            "eval_report": json.loads(row["eval_report_json"] or "{}"),
            "status": str(row["status"]),
            "decision_note": str(row["decision_note"] or ""),
            "created_at": str(row["created_at"]),
            "decided_at": row["decided_at"],
        }

    # ---------------------------------------------------------------- Skills & Rollback
    def list_skills(self, *, status: str | None = "active") -> list[dict[str, Any]]:
        with self.agent_store._lock:
            if status and status != "all":
                rows = self.agent_store.conn.execute(
                    "SELECT * FROM evolution_skills WHERE status = ? ORDER BY skill_key ASC, version DESC",
                    (status,),
                ).fetchall()
            else:
                rows = self.agent_store.conn.execute(
                    "SELECT * FROM evolution_skills ORDER BY skill_key ASC, version DESC"
                ).fetchall()
        return [self._decode_skill(r) for r in rows]

    def get_active_skill(self, skill_key: str) -> dict[str, Any] | None:
        with self.agent_store._lock:
            row = self.agent_store.conn.execute(
                "SELECT * FROM evolution_skills WHERE skill_key = ? AND status = 'active' ORDER BY version DESC LIMIT 1",
                (skill_key,),
            ).fetchone()
        return self._decode_skill(row) if row is not None else None

    def list_skill_versions(self, skill_key: str) -> list[dict[str, Any]]:
        with self.agent_store._lock:
            rows = self.agent_store.conn.execute(
                "SELECT * FROM evolution_skills WHERE skill_key = ? ORDER BY version DESC",
                (skill_key,),
            ).fetchall()
        return [self._decode_skill(r) for r in rows]

    def rollback_skill(self, skill_key: str, *, target_version: int | None = None) -> dict[str, Any]:
        """将技能回滚至指定历史版本（默认回退至上一版本），保留全部历史审计记录并推进 skill_index Epoch。"""
        now = _now_iso()
        with self.agent_store._lock:
            rows = self.agent_store.conn.execute(
                "SELECT * FROM evolution_skills WHERE skill_key = ? ORDER BY version DESC",
                (skill_key,),
            ).fetchall()
            if not rows:
                raise ValueError(f"未找到技能：{skill_key}")

            versions = [self._decode_skill(r) for r in rows]
            active = next((v for v in versions if v["status"] == "active"), None)
            by_ver = {v["version"]: v for v in versions}

            if target_version is not None:
                tv = int(target_version)
                target = by_ver.get(tv)
                if target is None:
                    raise ValueError(f"技能 {skill_key} 不存在历史版本 v{tv}")
                if active is not None and active["version"] == tv:
                    raise ValueError(f"技能 {skill_key} 当前已处于激活版本 v{tv}")
            else:
                if active is None:
                    target = versions[0]
                else:
                    parent_v = active.get("parent_version")
                    if parent_v is not None and int(parent_v) in by_ver and int(parent_v) != active["version"]:
                        target = by_ver[int(parent_v)]
                    else:
                        older = [v for v in versions if v["version"] < active["version"]]
                        if not older:
                            raise ValueError(f"技能 {skill_key} 没有可回滚的历史版本")
                        target = older[0]

            self.agent_store.conn.execute(
                "UPDATE evolution_skills SET status = 'archived', updated_at = ? WHERE skill_key = ? AND status = 'active'",
                (now, skill_key),
            )
            self.agent_store.conn.execute(
                "UPDATE evolution_skills SET status = 'active', updated_at = ? WHERE id = ?",
                (now, target["id"]),
            )
            self.agent_store.conn.commit()
            restored_row = self.agent_store.conn.execute(
                "SELECT * FROM evolution_skills WHERE id = ?",
                (target["id"],),
            ).fetchone()

        self.epoch_bus.bump("skill_index")
        restored = self._decode_skill(restored_row)
        restored["rolled_back_from_version"] = active["version"] if active is not None else None
        return restored

    @staticmethod
    def _decode_skill(row: Any) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "skill_key": str(row["skill_key"]),
            "version": int(row["version"]),
            "domain": str(row["domain"]),
            "title": str(row["title"]),
            "trigger_hint": str(row["trigger_hint"] or ""),
            "content_md": str(row["content_md"]),
            "status": str(row["status"]),
            "parent_version": int(row["parent_version"]) if row["parent_version"] is not None else None,
            "proposal_id": str(row["proposal_id"] or ""),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    # ---------------------------------------------------------------- Progressive Disclosure Index
    def build_skill_index_md(self) -> str:
        """构造 L1 Segment 1 渐进披露技能目录（按 skill_key 升序，仅含摘要元数据，绝不倾倒正文）。"""
        actives = self.list_skills(status="active")
        if not actives:
            return ""
        lines = ["## 已激活技能目录（按需调用 skills.load_content 加载全文）"]
        for sk in sorted(actives, key=lambda x: x["skill_key"]):
            hint = " ".join(str(sk.get("trigger_hint") or "").split())[:80]
            title = " ".join(str(sk.get("title") or "").split())[:50]
            lines.append(f"- `{sk['skill_key']}` (v{sk['version']}) — {title}：{hint}")
        return "\n".join(lines)

    # ---------------------------------------------------------------- Demo Seeding
    def seed_demo_evolution(self, fixed_today: date | None = None) -> dict[str, Any]:
        """在演示模式下幂等预置 1 条已激活技能 + 1 条通过 Eval Gate 的待审批进化提案。"""
        ts = f"{fixed_today.isoformat()}T09:00:00+00:00" if fixed_today is not None else _now_iso()
        seeded_skill = False
        seeded_proposal = False

        demo_skill_md = (
            "# 账本复核与消费汇总风格\n\n"
            "触发提示：复核月度收支、汇总分类占比或排查大额异动支出时加载\n\n"
            "## 执行规范\n"
            "- 先给出一句话核心结论，再列出本月总支出、净结余与待确认笔数。\n"
            "- 按分类降序展示前 5 项支出，并注明数据来自确定性账本工具快照。\n"
            "- 发现异常大额或疑似重复扣费时，主动提示用户核对，不擅自改动原始账单。\n"
        )

        demo_proposal_md = (
            "# 购车候选横向对比输出模板\n\n"
            "触发提示：对比两款及以上意向车型的首期投入、月供与综合评分时加载\n\n"
            "## 蒸馏规则\n"
            "- 优先使用紧凑 Markdown 对比表展示落地价、首期投入、月供与总分差异。\n"
            "- 明确标注是否影响购房目标落地月，避免只看单车价格忽略联动现金流。\n"
        )

        with self.agent_store._lock:
            has_skill = self.agent_store.conn.execute(
                "SELECT 1 FROM evolution_skills WHERE skill_key = 'ledger.review_style' LIMIT 1"
            ).fetchone()
            if has_skill is None:
                self.agent_store.conn.execute(
                    "INSERT INTO evolution_skills("
                    "id, skill_key, version, domain, title, trigger_hint, content_md, status, "
                    "parent_version, proposal_id, created_at, updated_at"
                    ") VALUES(?,?,?,?,?,?,?,'active',NULL,'seed_demo',?,?)",
                    (
                        "skl_demo_ledger_review_v1",
                        "ledger.review_style",
                        1,
                        "ledger",
                        "账本复核与消费汇总风格",
                        "复核月度收支、汇总分类占比或排查大额异动支出时加载",
                        demo_skill_md,
                        ts,
                        ts,
                    ),
                )
                seeded_skill = True

            has_prop = self.agent_store.conn.execute(
                "SELECT 1 FROM evolution_proposals WHERE id = 'evp_demo_car_compare' LIMIT 1"
            ).fetchone()
            if has_prop is None:
                has_trace = self.agent_store.conn.execute(
                    "SELECT 1 FROM evolution_traces WHERE id = 'trc_demo_car_style_1' LIMIT 1"
                ).fetchone()
                if has_trace is None:
                    self.agent_store.conn.execute(
                        "INSERT INTO evolution_traces("
                        "id, session_id, domain, kind, original_output, user_correction, context_json, distilled, created_at"
                        ") VALUES(?,?,?,?,?,?,?,1,?)",
                        (
                            "trc_demo_car_style_1",
                            "sess_demo_welcome",
                            "car",
                            "style_preference",
                            "文字分段罗列各候选方案参数",
                            "以后对比候选车型时直接用简洁表格列出落地价、首期、月供与对购房落地月的影响",
                            json.dumps({"source": "demo_seed"}, ensure_ascii=False),
                            ts,
                        ),
                    )
                eval_report = self.evaluate_proposal_content(
                    demo_proposal_md,
                    skill_key="car.style_preference",
                    trigger_hint="对比两款及以上意向车型的首期投入、月供与综合评分时加载",
                )
                self.agent_store.conn.execute(
                    "INSERT INTO evolution_proposals("
                    "id, skill_key, domain, proposal_kind, title, rationale, current_md, proposed_md, "
                    "trace_ids_json, eval_report_json, status, decision_note, created_at, decided_at"
                    ") VALUES(?,?,?,?,?,?,?,?,?,?,'pending','',?,NULL)",
                    (
                        "evp_demo_car_compare",
                        "car.style_preference",
                        "car",
                        "create",
                        "购车候选横向对比输出模板",
                        "基于演示纠偏轨迹蒸馏，已通过安全红线与字符预算检查，等待人工审批上线。",
                        "",
                        demo_proposal_md,
                        json.dumps(["trc_demo_car_style_1"], ensure_ascii=False),
                        json.dumps(eval_report, ensure_ascii=False),
                        ts,
                    ),
                )
                seeded_proposal = True
            self.agent_store.conn.commit()

        if seeded_skill:
            self.epoch_bus.bump("skill_index")

        return {
            "seeded_skill": seeded_skill,
            "seeded_proposal": seeded_proposal,
        }
