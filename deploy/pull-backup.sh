#!/usr/bin/env bash
# 本机一键拉回服务器 SQLite 备份及原件目录（vault / statements / reports）到本地 .lifehub/cloud-backups/（已在 .gitignore 中忽略）
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"

for env_file in "${ROOT_DIR}/deploy/.deploy.env" "${ROOT_DIR}/.deploy.env"; do
    if [ -f "${env_file}" ]; then
        # shellcheck disable=SC1090
        set -a && source "${env_file}" && set +a
        break
    fi
done

REMOTE_HOST="${REMOTE_HOST:?请先在 deploy/.deploy.env 或环境变量中设置 REMOTE_HOST}"
BACKUP_BASE="${LOCAL_DATA_ROOT:-${ROOT_DIR}}"
DEST_DIR="${BACKUP_BASE}/.lifehub/cloud-backups"

mkdir -p "${DEST_DIR}"

echo "==> 先在服务器触发一次最新在线备份"
ssh -o BatchMode=yes "${REMOTE_HOST}" "systemctl start lifehub-backup.service"

echo "==> 同步备份目录到 ${DEST_DIR}"
rsync -az "${REMOTE_HOST}:/var/lib/lifehub/backup/" "${DEST_DIR}/"

for sub in vault statements reports; do
    if ssh -o BatchMode=yes "${REMOTE_HOST}" "[ -d /var/lib/lifehub/${sub} ]"; then
        mkdir -p "${DEST_DIR}/${sub}"
        echo "==> 同步 /var/lib/lifehub/${sub}/ 到 ${DEST_DIR}/${sub}/"
        rsync -az "${REMOTE_HOST}:/var/lib/lifehub/${sub}/" "${DEST_DIR}/${sub}/"
    fi
done

echo "==> 已同步最近备份文件："
ls -lht "${DEST_DIR}" | head -n 10
