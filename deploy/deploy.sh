#!/usr/bin/env bash
# 本机一键发布脚本（支持开源代码仓 + 私有数据仓双仓架构）：
#   1. 本地检查（lifehub check）+ 前端构建（pnpm build）
#   2. 服务器分别拉取代码仓（APP_DIR）与私有数据仓（DATA_DIR）最新提交
#   3. rsync 同步前端 dist/ 到 /opt/lifehub/web-dist/
#   4. 同步 systemd/Nginx 配置、按需更新 venv、重启服务并冒烟检查
#
# 使用方式：
#   cp deploy/deploy.env.example deploy/.deploy.env   # 填写你自己的服务器与路径（不进 git）
#   bash deploy/deploy.sh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"

# 优先读取未入库的本机部署配置
for env_file in "${ROOT_DIR}/deploy/.deploy.env" "${ROOT_DIR}/.deploy.env"; do
    if [ -f "${env_file}" ]; then
        # shellcheck disable=SC1090
        set -a && source "${env_file}" && set +a
        break
    fi
done

REMOTE_HOST="${REMOTE_HOST:?请先在 deploy/.deploy.env 或环境变量中设置 REMOTE_HOST}"
SERVER_IP="${SERVER_IP:?请先在 deploy/.deploy.env 或环境变量中设置 SERVER_IP}"
LISTEN_PORT="${LISTEN_PORT:-8443}"
APP_DIR="${APP_DIR:-/opt/lifehub/app}"
DATA_DIR="${DATA_DIR:-/opt/lifehub/data}"
LOCAL_DATA_ROOT="${LOCAL_DATA_ROOT:-${LIFEHUB_DATA_ROOT:-}}"
SKIP_CHECK="${SKIP_CHECK:-0}"

if [ "${SKIP_CHECK}" != "1" ]; then
    if [ -n "${LOCAL_DATA_ROOT}" ]; then
        echo "==> [1/6] 本地数据检查（lifehub check，数据仓：${LOCAL_DATA_ROOT}）"
        (cd "${ROOT_DIR}/apps/api" && LIFEHUB_DATA_ROOT="${LOCAL_DATA_ROOT}" "${ROOT_DIR}/.venv/bin/python" -m lifehub check)
    elif [ -d "${ROOT_DIR}/事实" ]; then
        echo "==> [1/6] 本地数据检查（lifehub check）"
        (cd "${ROOT_DIR}/apps/api" && "${ROOT_DIR}/.venv/bin/python" -m lifehub check)
    else
        echo "==> [1/6] 本地演示检查（未配置 LOCAL_DATA_ROOT，执行 lifehub check --demo）"
        (cd "${ROOT_DIR}/apps/api" && "${ROOT_DIR}/.venv/bin/python" -m lifehub check --demo)
    fi
else
    echo "==> [1/6] 已跳过本地 check（SKIP_CHECK=1）"
fi

echo "==> [2/6] 本地构建前端（pnpm build）"
(cd "${ROOT_DIR}/apps/web" && pnpm build)

echo "==> [3/6] 服务器拉取代码仓与私有数据仓最新提交"
ssh -o BatchMode=yes "${REMOTE_HOST}" "APP_DIR=${APP_DIR} DATA_DIR=${DATA_DIR} bash -s" <<'REMOTE_PULL'
set -euo pipefail
pull_repo() {
    local dir="$1"
    local label="$2"
    if [ ! -d "${dir}/.git" ]; then
        echo "错误：${label}目录 ${dir} 尚未克隆，请先完成 git clone。" >&2
        exit 1
    fi
    cd "${dir}"
    git fetch origin main
    git pull --ff-only origin main
    chown -R root:lifehub "${dir}"
    chmod -R g+rX,o-rwx "${dir}"
}

pull_repo "${APP_DIR}" "代码仓"
if [ "${DATA_DIR}" != "${APP_DIR}" ]; then
    pull_repo "${DATA_DIR}" "私有数据仓"
fi

# 运行期状态、账本、网页上传归档、对账单与轻量文档库统一写入 /var/lib/lifehub，git 仓库保持只读
install -d -o lifehub -g lifehub -m 750 /var/lib/lifehub/reports /var/lib/lifehub/statements /var/lib/lifehub/vault
REMOTE_PULL

echo "==> [4/6] 同步前端静态产物到服务器 /opt/lifehub/web-dist/"
rsync -az --delete "${ROOT_DIR}/apps/web/dist/" "${REMOTE_HOST}:/opt/lifehub/web-dist/"

echo "==> [5/6] 按需更新 Python 依赖、同步 systemd/Nginx 配置并重启服务"
ssh -o BatchMode=yes "${REMOTE_HOST}" "APP_DIR=${APP_DIR} SERVER_IP=${SERVER_IP} LISTEN_PORT=${LISTEN_PORT} bash -s" <<'REMOTE_APPLY'
set -euo pipefail
REQ="${APP_DIR}/apps/api/requirements.lock"
STAMP="/opt/lifehub/venv/.requirements.sha256"
CUR_SHA="$(sha256sum "${REQ}" | awk '{print $1}')"
OLD_SHA="$(cat "${STAMP}" 2>/dev/null || true)"
if [ "${CUR_SHA}" != "${OLD_SHA}" ]; then
    echo "    检测到 requirements.lock 变更，更新虚拟环境依赖..."
    /opt/lifehub/venv/bin/pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple -r "${REQ}"
    echo "${CUR_SHA}" > "${STAMP}"
fi

# 同步 systemd 单元与定时备份（兼容自定义 APP_DIR）
sed "s|/opt/lifehub/app|${APP_DIR}|g" "${APP_DIR}/deploy/lifehub.service" > /etc/systemd/system/lifehub.service
sed "s|/opt/lifehub/app|${APP_DIR}|g" "${APP_DIR}/deploy/lifehub-backup.service" > /etc/systemd/system/lifehub-backup.service
cp "${APP_DIR}/deploy/lifehub-backup.timer" /etc/systemd/system/lifehub-backup.timer
systemctl daemon-reload
systemctl enable lifehub.service lifehub-backup.timer

# 渲染并校验 Nginx 配置
sed -e "s/__SERVER_IP__/${SERVER_IP}/g" -e "s/__LISTEN_PORT__/${LISTEN_PORT}/g" \
    "${APP_DIR}/deploy/nginx-lifehub.conf.template" > /etc/nginx/conf.d/lifehub.conf
nginx -t
systemctl enable nginx

if [ ! -f /etc/lifehub/lifehub.env ]; then
    echo "警告：/etc/lifehub/lifehub.env 尚未创建，请先按 deploy/lifehub.env.example 创建并设置登录密码哈希。" >&2
    exit 2
fi

chown -R root:nginx /opt/lifehub/web-dist
chmod -R g+rX,o+rX /opt/lifehub/web-dist

systemctl restart lifehub.service
systemctl start lifehub-backup.timer
systemctl reload-or-restart nginx
REMOTE_APPLY

echo "==> [6/6] 线上冒烟验收"
ssh -o BatchMode=yes "${REMOTE_HOST}" "LISTEN_PORT=${LISTEN_PORT} bash -s" <<'REMOTE_VERIFY'
set -euo pipefail
sleep 1
curl -fsS http://127.0.0.1:8787/healthz
echo ""
curl -fsSk "https://127.0.0.1:${LISTEN_PORT}/api/v1/auth/status"
echo ""
CODE="$(curl -sSk -o /dev/null -w '%{http_code}' "https://127.0.0.1:${LISTEN_PORT}/api/v1/meta")"
if [ "${CODE}" != "401" ]; then
    echo "异常：未登录访问 /api/v1/meta 预期 401，实际返回 ${CODE}" >&2
    exit 1
fi
echo "验收通过：未登录访问 /api/v1/meta 已正确返回 401。"
REMOTE_VERIFY

echo "==> 发布完成：https://${SERVER_IP}:${LISTEN_PORT}"
