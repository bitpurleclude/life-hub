# -*- coding: utf-8 -*-
"""双仓分离 CLI 能力测试：init-data 脚手架、--data-root 外部数据仓校验与缺失提示。"""
from __future__ import annotations

from pathlib import Path

from lifehub.cli import main as cli_main


def test_init_data_and_external_data_root_check(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("LIFEHUB_DATA_ROOT", raising=False)
    data_dir = tmp_path / "my-private-data"

    # 1. 初始化独立个人数据目录
    rc_init = cli_main(["init-data", str(data_dir)])
    assert rc_init == 0
    assert (data_dir / "事实" / "个人画像.yaml").is_file()
    assert (data_dir / "买车" / "数据" / "车选.yaml").is_file()
    assert (data_dir / "收支" / "报表" / ".gitkeep").is_file()
    assert (data_dir / ".gitignore").is_file()
    assert (data_dir / "README.md").is_file()

    # 2. 目标目录非空且不带 --force 时拒绝覆盖
    assert cli_main(["init-data", str(data_dir)]) == 1

    # 3. 通过 --data-root 直接对该独立数据仓跑 check
    rc_check = cli_main(["check", "--data-root", str(data_dir)])
    assert rc_check == 0


def test_check_missing_real_data_prints_friendly_hint(tmp_path: Path, capsys, monkeypatch):
    empty_dir = tmp_path / "empty-code-repo"
    empty_dir.mkdir()
    monkeypatch.delenv("LIFEHUB_DATA_ROOT", raising=False)

    rc = cli_main(["check", "--data-root", str(empty_dir)])
    assert rc == 1
    err = capsys.readouterr().err
    assert "LIFEHUB_DATA_ROOT" in err
    assert "init-data" in err
