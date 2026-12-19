#!/usr/bin/env bash
# 建后端的本地环境：在仓库根创建 .venv 并装好依赖。
#
#   bash apps/api/scripts/setup.sh
#
# 这台 WSL 的系统 Python 缺 ensurepip，普通方式建不了带 pip 的虚拟环境，
# 所以这里先用 --without-pip 建目录，再用系统 pip 往那个解释器里装包。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
PY="${PYTHON:-python3}"
INDEX="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"

if [ ! -x .venv/bin/python ]; then
  "$PY" -m venv .venv 2>/dev/null || "$PY" -m venv --without-pip .venv
fi

DEPS=$("$PY" - <<'EOF'
import tomllib
project = tomllib.load(open("apps/api/pyproject.toml", "rb"))["project"]
print(" ".join(project["dependencies"] + project["optional-dependencies"]["dev"]))
EOF
)

if .venv/bin/python -c "import pip" 2>/dev/null; then
  .venv/bin/python -m pip install --no-cache-dir -i "$INDEX" $DEPS
else
  "$PY" -m pip --python .venv/bin/python install --no-cache-dir -i "$INDEX" $DEPS
fi

.venv/bin/python -c "import fastapi, pydantic, yaml, pytest, httpx, uvicorn, jsonschema, referencing; print('依赖就绪')"
cat <<EOF

环境已就绪。以后这样用：

  source .venv/bin/activate
  cd apps/api
  python -m lifehub serve        # 演示数据，http://127.0.0.1:8787/api/docs
  python -m lifehub check        # 检查闸门
  pytest
EOF
