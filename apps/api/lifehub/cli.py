# -*- coding: utf-8 -*-
"""命令行入口。

  python -m lifehub check              检查闸门（默认查真实数据；加 --demo 查演示数据）
  python -m lifehub serve              起接口服务（默认演示数据、只监听本机、端口 8787）
  python -m lifehub export-contract    重新导出 contracts/

在 apps/api 目录下运行，或者把 apps/api 加进 PYTHONPATH。
"""
from __future__ import annotations

import argparse
import getpass
import os
import shutil
import sys
from pathlib import Path

from lifehub import __version__
from lifehub.checks import run_checks, summary
from lifehub.settings import DEMO_ROOT, load_settings
from lifehub.sources import load_world

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def cmd_check(demo: bool) -> int:
    s_cfg = load_settings(demo_override=demo)
    if not demo and not (s_cfg.data_root / "事实").is_dir():
        print(
            f"未在数据目录找到真实数据（缺少 {s_cfg.data_root / '事实'}）。\n"
            "如果代码仓与个人数据仓已分离，请通过环境变量 LIFEHUB_DATA_ROOT 或参数 --data-root 指定数据仓路径；\n"
            "若仅验证开源演示数据，请运行：python -m lifehub check --demo\n"
            "若需初始化新的个人数据目录，请运行：python -m lifehub init-data <目标路径>",
            file=sys.stderr,
        )
        return 1
    w = load_world(s_cfg.data_root, demo)
    task_states: dict[str, dict] | None = None
    if not demo and s_cfg.state_db is not None and s_cfg.state_db.is_file():
        from lifehub.state import StateStore

        store = StateStore(s_cfg.state_db)
        try:
            task_states = store.all()
        finally:
            store.conn.close()
    findings = run_checks(w, task_states=task_states)
    s = summary(findings)
    print(f"检查闸门 · {'演示' if demo else '真实'}数据 · 错误 {s['errors']} · 警告 {s['warnings']} · 共 {len(findings)} 条")
    for x in findings:
        where = f"[{x.matter}] " if x.matter else ""
        print(f"  {x.level:<5} {x.code:<24} {where}{x.message}")
    return 1 if s["errors"] else 0


def cmd_serve(host: str, port: int) -> int:
    import uvicorn

    from lifehub.api.main import create_app

    if host not in LOOPBACK and os.environ.get("LIFEHUB_ALLOW_LAN") != "1" and os.environ.get("LIFEHUB_REQUIRE_AUTH") != "1":
        print("拒绝启动：监听非本机地址必须显式设置 LIFEHUB_ALLOW_LAN=1 或 LIFEHUB_REQUIRE_AUTH=1。",
              file=sys.stderr)
        return 2
    s = load_settings()
    mode = "演示数据" if s.demo else "真实数据"
    docs_hint = "接口文档已关闭" if s.disable_docs else "接口文档 /api/docs"
    print(f"life-hub {__version__} · {mode} · http://{host}:{port} · {docs_hint}")
    if not s.demo and s.state_db:
        print(f"状态库：{s.state_db}")
    uvicorn.run(create_app(s), host=host, port=port, log_level="info")
    return 0


def cmd_hash_password(from_stdin: bool) -> int:
    from lifehub.auth import hash_password

    if from_stdin:
        pwd = sys.stdin.read().rstrip("\r\n")
    else:
        pwd = getpass.getpass("请输入登录密码：")
        confirm = getpass.getpass("请再次输入确认：")
        if pwd != confirm:
            print("两次输入的密码不一致。", file=sys.stderr)
            return 1
    if len(pwd) < 8:
        print("密码长度至少需要 8 位。", file=sys.stderr)
        return 1
    print(hash_password(pwd))
    return 0


def cmd_generate_vault_key() -> int:
    from lifehub.infra.secret_vault import generate_master_key

    print(generate_master_key())
    return 0


def cmd_backup(keep: int) -> int:
    from lifehub.backup import backup_real_databases

    s = load_settings(demo_override=False)
    saved = backup_real_databases(
        s.state_db,
        s.ledger_db,
        s.effective_agent_db,
        vault_dir=s.effective_vault_dir,
        keep=keep,
    )
    if not saved:
        print("未找到可备份的 SQLite 数据库或文档库文件（state.db / ledger.db / agent.db / vault）。")
        return 0
    for p in saved:
        print(f"已备份：{p}")
    return 0


def cmd_mcp(transport: str, readonly: bool, demo: bool) -> int:
    from datetime import date

    from lifehub.agent import AgentStore
    from lifehub.cache import CacheStore, EpochBus, Singleflight, SnapshotManager, SpilloverManager
    from lifehub.evolution import EvolutionEngine
    from lifehub.ledger import connect
    from lifehub.ledger_demo import seed_demo
    from lifehub.mcp import MCPServer, run_stdio_server
    from lifehub.sources import get_world
    from lifehub.state import StateStore
    from lifehub.tools import ToolContext, ToolGateway, build_default_registry
    from lifehub.vault import VaultManager

    if transport != "stdio":
        print("远程 HTTP 传输请直接通过 `python -m lifehub serve` 并设置 LIFEHUB_MCP_HTTP_ENABLED=1 启动。", file=sys.stderr)
        return 2

    s = load_settings(demo_override=True if demo else None)
    store = StateStore(s.state_db)
    cache = CacheStore(s.effective_cache_db)
    agent_store = AgentStore(s.effective_agent_db)
    led = seed_demo(connect()) if s.demo else (connect(s.ledger_db) if s.ledger_db and s.ledger_db.is_file() else None)
    sf = Singleflight()
    epoch_bus = EpochBus(store=store, data_root=s.data_root, ledger_provider=lambda: led)
    snapshots = SnapshotManager(cache=cache, epoch_bus=epoch_bus, singleflight=sf)
    spillover = SpilloverManager(cache)
    vault_mgr = VaultManager(vault_dir=s.effective_vault_dir, agent_store=agent_store, cache_store=cache, epoch_bus=epoch_bus)
    evo_engine = EvolutionEngine(agent_store=agent_store, epoch_bus=epoch_bus)
    if s.demo:
        vault_mgr.seed_demo_vault(fixed_today=s.fixed_today)
        evo_engine.seed_demo_evolution(fixed_today=s.fixed_today)
    reg = build_default_registry()
    gateway = ToolGateway(reg, singleflight=sf)

    def _ctx_factory(channel: str) -> ToolContext:
        return ToolContext(
            world_provider=lambda: get_world(s.data_root, s.demo),
            state=store,
            ledger_provider=lambda: led,
            settings=s,
            today_provider=lambda: s.fixed_today or date.today(),
            epoch_bus=epoch_bus,
            cache=cache,
            snapshots=snapshots,
            spillover=spillover,
            agent_store=agent_store,
            vault_manager=vault_mgr,
            evolution_engine=evo_engine,
            channel=channel,
            readonly_mode=bool(readonly or s.mcp_readonly),
        )

    server = MCPServer(gateway=gateway, context_factory=_ctx_factory)
    try:
        return run_stdio_server(server)
    finally:
        if led is not None:
            led.conn.close()
        agent_store.close()
        cache.close()
        store.conn.close()


def cmd_car_radar(mode: str, dry_run: bool) -> int:
    import json
    from lifehub.radar import CarRadarRunner, RadarError
    from lifehub.state import StateStore

    s = load_settings(demo_override=False)
    w = load_world(s.data_root, demo=False)
    store = StateStore(s.state_db)
    runner = CarRadarRunner(settings=s, store=store)
    try:
        res = runner.run_sync(w, mode="monthly" if mode == "monthly" else "routine", trigger="cli", dry_run=dry_run)
    except RadarError as exc:
        print(f"选车雷达执行失败：{exc}", file=sys.stderr)
        return 1
    finally:
        store.conn.close()
    print(
        f"选车雷达完成 · 模式={mode} · 抓取 {res.get('fetched_count', 0)} 条 · "
        f"新增 {res.get('inserted_count', 0)} 条 · 去重 {res.get('deduped_count', 0)} 条"
    )
    if res.get("summary"):
        print(f"摘要：{res['summary']}")
    if dry_run:
        print(json.dumps(res.get("items", []), ensure_ascii=False, indent=2))
    return 0


def cmd_import_ledger(xlsx: str | None, review_zip: str | None, db: str | None) -> int:
    from lifehub.ledger_import import import_from_archive

    s = load_settings(demo_override=False)
    reports_dir = s.reports_dir
    if xlsx:
        xlsx_path = Path(xlsx)
    else:
        cands = sorted(reports_dir.glob("统一收支报表_*.xlsx"))
        if not cands:
            print(f"未找到统一收支报表_*.xlsx（目录：{reports_dir}）", file=sys.stderr)
            return 1
        xlsx_path = cands[-1]
    if review_zip:
        zip_path: Path | None = Path(review_zip)
    else:
        zcands = sorted(reports_dir.glob("AI复核包_*.zip"))
        zip_path = zcands[-1] if zcands else None
    db_path = Path(db) if db else s.default_ledger_db
    info = import_from_archive(db_path, xlsx_path, zip_path)
    print(f"已导入真实账本：{info['db']}")
    print(
        f"区间 {info['date_from']} ~ {info['date_to']} · 交易 {info['transactions']} 笔 · "
        f"类目 {info['categories']} 个 · 规则 {info['rules']} 条 · 待确认 {info['pending']} 笔 · "
        f"未认领修订 {info.get('unclaimed_edits', 0)} 条"
    )
    return 0


def cmd_sync_statements(eml: str | None, reparse_id: int | None, dry_run: bool, db: str | None) -> int:
    import json
    from lifehub.ledger import connect
    from lifehub.statement_sync import StatementSyncError, StatementSyncRunner

    s = load_settings(demo_override=False)
    db_path = Path(db) if db else s.default_ledger_db
    led = None if (dry_run and eml) else connect(db_path)
    runner = StatementSyncRunner(settings=s, ledger_provider=lambda: led)
    try:
        if reparse_id is not None:
            res = runner.reparse_statement(reparse_id)
        elif eml:
            eml_path = Path(eml)
            if not eml_path.is_file():
                print(f"文件不存在：{eml_path}", file=sys.stderr)
                return 1
            res = runner.ingest_bytes(
                eml_path.read_bytes(),
                filename=eml_path.name,
                trigger="cli",
                dry_run=dry_run,
                require_bank=True,
            )
        else:
            res = runner.sync_imap(trigger="cli", dry_run=dry_run)
    except StatementSyncError as exc:
        print(f"银行对账单同步失败：{exc}", file=sys.stderr)
        return 1
    finally:
        if led is not None:
            led.conn.close()

    print(res.get("summary") or res.get("message") or f"完成：status={res.get('status')}")
    if dry_run:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("status") in {"ok", "imported", "duplicate"} else 1


def cmd_init_data(target: str, force: bool) -> int:
    """从演示模板初始化一份可独立管理的个人私有数据目录。"""
    dest = Path(target).expanduser().resolve()
    if dest.exists() and any(dest.iterdir()) and not force:
        print(f"目标目录非空：{dest}（如需覆盖写入请加 --force）", file=sys.stderr)
        return 1
    dest.mkdir(parents=True, exist_ok=True)
    for child in sorted(DEMO_ROOT.iterdir()):
        dst_child = dest / child.name
        if child.is_dir():
            shutil.copytree(child, dst_child, dirs_exist_ok=True)
        else:
            shutil.copy2(child, dst_child)
    (dest / "收支" / "报表").mkdir(parents=True, exist_ok=True)
    (dest / "收支" / "报表" / ".gitkeep").touch(exist_ok=True)

    gitignore = dest / ".gitignore"
    if not gitignore.exists() or force:
        gitignore.write_text(
            "# 本地运行态与敏感环境配置（绝不提交）\n"
            ".lifehub/\n"
            ".env\n"
            ".env.local\n"
            ".deploy.env\n"
            "~$*\n"
            "Thumbs.db\n"
            "desktop.ini\n",
            encoding="utf-8",
        )
    readme = dest / "README.md"
    if not readme.exists() or force:
        readme.write_text(
            "# life-hub 个人私有数据仓\n\n"
            "> **警告：本仓库存放个人财务与生活决策数据，必须保持 Private，切勿公开！**\n\n"
            "## 目录说明\n\n"
            "- `事实/`：个人画像、存款/公积金基线、地方购车与住房政策\n"
            "- `买车/`：候选车型、品牌金融政策、评分规则、待办与雷达配置\n"
            "- `房产/`：购房方案与待办\n"
            "- `收支/`：收支元数据与 `报表/` 归档目录\n\n"
            "## 联动代码仓使用\n\n"
            "```bash\n"
            f"export LIFEHUB_DATA=real\n"
            f"export LIFEHUB_DATA_ROOT={dest}\n"
            "python -m lifehub check\n"
            "python -m lifehub serve\n"
            "```\n",
            encoding="utf-8",
        )
    print(f"已初始化个人数据目录模板：{dest}")
    print("后续建议：")
    print(f"  1. cd {dest} && git init  # 推送到你的 Private 私有仓库")
    print(f"  2. 将其中的示例数字替换为你的真实数据，并执行：python -m lifehub --data-root {dest} check")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lifehub", description="life-hub 后端")
    p.add_argument("--demo", action="store_true", help="用演示数据（只对 check 有意义；serve 用环境变量 LIFEHUB_DATA）")
    p.add_argument("--data-root", default=None, help="指定真实数据仓目录（覆盖 LIFEHUB_DATA_ROOT）")
    sub = p.add_subparsers(dest="cmd", required=True)
    chk = sub.add_parser("check", help="跑检查闸门")
    chk.add_argument("--demo", dest="check_demo", action="store_true", help="用演示数据")
    chk.add_argument("--data-root", dest="sub_data_root", default=None, help="指定真实数据仓目录")
    serve = sub.add_parser("serve", help="起接口服务")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8787)
    serve.add_argument("--data-root", dest="sub_data_root", default=None, help="指定真实数据仓目录")
    init_d = sub.add_parser("init-data", help="从演示数据模板初始化一份独立的个人私有数据目录")
    init_d.add_argument("target", help="要创建或初始化的目标目录路径")
    init_d.add_argument("--force", action="store_true", help="目标目录非空时允许覆盖模板文件")
    sub.add_parser("export-contract", help="重新导出 contracts/")
    imp = sub.add_parser("import-ledger", help="从 统一收支报表_*.xlsx 与 AI复核包_*.zip 导入真实账本到本地 SQLite")
    imp.add_argument("--xlsx", default=None)
    imp.add_argument("--review-zip", default=None)
    imp.add_argument("--db", default=None)
    hp = sub.add_parser("hash-password", help="生成 scrypt 密码哈希（写入 LIFEHUB_AUTH_PASSWORD_HASH）")
    hp.add_argument("--stdin", action="store_true", help="从标准输入读取密码（适合脚本使用）")
    sub.add_parser("generate-vault-key", help="生成 32 字节 AES-256-GCM 账单密码簿主密钥（写入 LIFEHUB_VAULT_MASTER_KEY）")
    bk = sub.add_parser("backup", help="执行 SQLite 在线备份并轮转旧备份")
    bk.add_argument("--keep", type=int, default=14, help="每个库保留的最近备份份数（默认 14）")
    rd = sub.add_parser("car-radar", help="执行一次选车情报雷达联网检索（需配置 LIFEHUB_DEEPSEEK_API_KEY）")
    rd.add_argument("--mode", choices=["routine", "monthly"], default="routine", help="routine 常规巡检 | monthly 每月大更新")
    rd.add_argument("--dry-run", action="store_true", help="仅联网检索并打印结果，不写入 state.db")
    st = sub.add_parser("sync-statements", help="拉取或解析银行信用卡电子对账单（招行/工行）并入账 ledger.db")
    st.add_argument("--eml", default=None, help="直接解析本地 .eml 或 .html 账单文件")
    st.add_argument("--reparse", type=int, default=None, help="按 bill_statements.id 从本地原件库无损重解析")
    st.add_argument("--dry-run", action="store_true", help="仅解析核平并打印结果，不落盘、不写库")
    st.add_argument("--db", default=None, help="指定 ledger.db 路径（默认读 LIFEHUB_LEDGER_DB）")
    mc = sub.add_parser("mcp", help="启动 MCP Server（默认 stdio 模式，供本地 IDE 智能体直连）")
    mc.add_argument("--transport", choices=["stdio"], default="stdio")
    mc.add_argument("--readonly", action="store_true", help="强制只读模式（禁用 T1/T2 写工具）")
    mc.add_argument("--demo", dest="mcp_demo", action="store_true", help="使用演示数据启动 MCP")
    mc.add_argument("--data-root", dest="sub_data_root", default=None, help="指定真实数据仓目录")
    args = p.parse_args(argv)
    data_root_arg = getattr(args, "sub_data_root", None) or args.data_root
    if data_root_arg:
        os.environ["LIFEHUB_DATA_ROOT"] = str(Path(data_root_arg).expanduser().resolve())
    if args.cmd == "check":
        return cmd_check(bool(args.demo or args.check_demo))
    if args.cmd == "serve":
        return cmd_serve(args.host, args.port)
    if args.cmd == "init-data":
        return cmd_init_data(args.target, bool(args.force))
    if args.cmd == "import-ledger":
        return cmd_import_ledger(args.xlsx, args.review_zip, args.db)
    if args.cmd == "hash-password":
        return cmd_hash_password(bool(args.stdin))
    if args.cmd == "generate-vault-key":
        return cmd_generate_vault_key()
    if args.cmd == "backup":
        return cmd_backup(args.keep)
    if args.cmd == "car-radar":
        return cmd_car_radar(args.mode, bool(args.dry_run))
    if args.cmd == "sync-statements":
        return cmd_sync_statements(args.eml, args.reparse, bool(args.dry_run), args.db)
    if args.cmd == "mcp":
        return cmd_mcp(args.transport, bool(args.readonly), bool(args.demo or args.mcp_demo))
    from lifehub.contract import export

    info = export()
    print(f"已导出：{info['openapi']}")
    print(f"接口路径 {info['paths']} 个，示例响应 {info['examples']} 份，写操作 {info['writes']} 个")
    return 0


if __name__ == "__main__":
    sys.exit(main())
