#!/usr/bin/env bash
# Linux 服务器（RHEL / Alibaba Cloud Linux / Rocky 等 dnf 系）首次初始化脚本（幂等，以 root 执行）
# 示例：
#   SERVER_IP=203.0.113.10 LISTEN_PORT=8443 \
#   APP_REPO_URL=https://github.com/<your-user>/life-hub.git \
#   DATA_REPO_URL=git@github-lifehub-data:<your-user>/life-hub-data.git \
#   bash setup-server.sh
set -euo pipefail

SERVER_IP="${SERVER_IP:?请通过环境变量传入 SERVER_IP（公网 IP 或域名）}"
LISTEN_PORT="${LISTEN_PORT:-8443}"
APP_REPO_URL="${APP_REPO_URL:-https://github.com/<your-user>/life-hub.git}"
DATA_REPO_URL="${DATA_REPO_URL:-git@github-lifehub-data:<your-user>/life-hub-data.git}"
DEPLOY_KEY="/root/.ssh/lifehub_data_deploy_ed25519"

echo "==> [1/7] 安装基础运行环境（Python 3.11 / Git / Nginx / rsync / OpenSSL）"
dnf install -y python3.11 python3.11-pip git nginx rsync openssl firewalld

echo "==> [2/7] 配置 2G Swap（如尚未启用）"
if ! swapon --show | grep -q '/swapfile'; then
    if [ ! -f /swapfile ]; then
        dd if=/dev/zero of=/swapfile bs=1M count=2048 status=progress
        chmod 600 /swapfile
        mkswap /swapfile
    fi
    swapon /swapfile
    grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "==> [3/7] 创建专用运行用户 lifehub 与目录结构"
if ! id -u lifehub >/dev/null 2>&1; then
    useradd --system --home-dir /var/lib/lifehub --shell /sbin/nologin lifehub
fi
install -d -m 755 /opt/lifehub /opt/lifehub/web-dist
install -d -o lifehub -g lifehub -m 750 /var/lib/lifehub /var/lib/lifehub/backup /var/lib/lifehub/inbox /var/lib/lifehub/reports /var/lib/lifehub/statements /var/lib/lifehub/vault
install -d -o root -g lifehub -m 750 /etc/lifehub
install -d -m 755 /etc/nginx/ssl/lifehub

echo "==> [4/7] 生成自签 IP TLS 证书（SAN=IP:${SERVER_IP}，如尚未存在）"
if [ ! -f /etc/nginx/ssl/lifehub/privkey.pem ]; then
    openssl req -x509 -nodes -newkey rsa:2048 -days 825 \
        -keyout /etc/nginx/ssl/lifehub/privkey.pem \
        -out /etc/nginx/ssl/lifehub/fullchain.pem \
        -subj "/CN=${SERVER_IP}" \
        -addext "subjectAltName=IP:${SERVER_IP}"
    chmod 600 /etc/nginx/ssl/lifehub/privkey.pem
    chmod 644 /etc/nginx/ssl/lifehub/fullchain.pem
fi

echo "==> [5/7] 生成私有数据仓只读 Deploy Key（如尚未存在）"
install -d -m 700 /root/.ssh
if [ ! -f "${DEPLOY_KEY}" ]; then
    ssh-keygen -t ed25519 -N "" -C "lifehub-data-readonly" -f "${DEPLOY_KEY}"
fi
if ! grep -q "Host github-lifehub-data" /root/.ssh/config 2>/dev/null; then
    cat >> /root/.ssh/config <<EOF

Host github-lifehub-data
    HostName github.com
    User git
    IdentityFile ${DEPLOY_KEY}
    IdentitiesOnly yes
EOF
    chmod 600 /root/.ssh/config
fi
ssh-keyscan -H github.com >> /root/.ssh/known_hosts 2>/dev/null || true
sort -u -o /root/.ssh/known_hosts /root/.ssh/known_hosts

echo "==> [6/7] 配置防火墙（仅放行 SSH 22 与 HTTPS ${LISTEN_PORT}）"
systemctl enable --now firewalld
firewall-cmd --permanent --add-service=ssh
firewall-cmd --permanent --add-port="${LISTEN_PORT}/tcp"
firewall-cmd --reload

echo "==> [7/7] 初始化 Python 3.11 虚拟环境"
if [ ! -d /opt/lifehub/venv ]; then
    python3.11 -m venv /opt/lifehub/venv
fi

echo ""
echo "================================================================"
echo "服务器基础环境已就绪！"
echo "请将以下【只读】公钥添加到【私有数据仓】的 GitHub Deploy keys（不要勾选 Allow write access）："
echo ""
cat "${DEPLOY_KEY}.pub"
echo ""
echo "添加完成后，在服务器分别克隆代码仓与私有数据仓："
echo "  git clone ${APP_REPO_URL} /opt/lifehub/app"
echo "  git clone ${DATA_REPO_URL} /opt/lifehub/data"
echo "然后在本机配置 deploy/.deploy.env 并执行 deploy/deploy.sh 完成发布。"
echo "================================================================"
