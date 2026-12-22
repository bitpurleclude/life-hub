# 生产服务器部署与运维说明（代码与个人数据双仓分离）

目标架构：公网 IP / 域名 + 非标 HTTPS 端口（默认 `8443`，可在 `.deploy.env` 自定义）+ 前后端原生登录鉴权 + 原生运行栈（Python 3.11 + `systemd` + Nginx）。

## 目录布局

| 服务器路径 | 用途 | 属主/权限 |
|---|---|---|
| `/opt/lifehub/app` | 开源代码仓克隆（公开 HTTPS 只读拉取） | `root:lifehub`（全程只读） |
| `/opt/lifehub/data` | 个人私有数据仓克隆（独立只读 Deploy Key 拉取） | `root:lifehub`（全程只读） |
| `/opt/lifehub/venv` | Python 3.11 虚拟环境（按 `requirements.lock` 锁定） | `root:root` |
| `/opt/lifehub/web-dist` | 本地构建后同步的前端静态产物 | `root:nginx` |
| `/var/lib/lifehub` | 运行期持久化数据（`state.db`、`ledger.db`、`agent.db`、`cache.db`（可重建缓存，不纳入备份）、`vault/`、`inbox/`、`reports/`、`statements/`、`backup/`） | `lifehub:lifehub`（`750`） |
| `/etc/lifehub/lifehub.env` | 环境变量与 `scrypt` 密码哈希（绝不进 git） | `root:root`（`600`） |
| `/etc/nginx/ssl/lifehub` | TLS 证书（默认自签 SAN IP 证书，可随时替换为域名证书） | `root:root`（私钥 `600`） |

## 首次部署步骤

1. 在云服务器控制台安全组入方向放行你选择的 HTTPS 端口（如 `8443`，**不要放行 `8787`**）。
2. 在服务器执行 `deploy/setup-server.sh` 初始化环境：
   ```bash
   SERVER_IP=<你的服务器IP> LISTEN_PORT=8443 \
   APP_REPO_URL=https://github.com/<your-user>/life-hub.git \
   DATA_REPO_URL=git@github-lifehub-data:<your-user>/life-hub-data.git \
   bash deploy/setup-server.sh
   ```
   将脚本输出的**只读公钥**添加到你的**私有数据仓** **Settings → Deploy keys**（不要勾选 Allow write access）。
3. 在服务器分别克隆公开代码仓与私有数据仓：
   ```bash
   git clone https://github.com/<your-user>/life-hub.git /opt/lifehub/app
   git clone git@github-lifehub-data:<your-user>/life-hub-data.git /opt/lifehub/data
   ```
4. 在服务器生成密码哈希并写入 `/etc/lifehub/lifehub.env`：
   ```bash
   cp /opt/lifehub/app/deploy/lifehub.env.example /etc/lifehub/lifehub.env
   /opt/lifehub/venv/bin/python -m lifehub hash-password
   # 把输出的 scrypt$... 填入 LIFEHUB_AUTH_PASSWORD_HASH
   chown root:root /etc/lifehub/lifehub.env && chmod 600 /etc/lifehub/lifehub.env
   ```
5. 如需迁移本机已有运行期数据库与文档原件到 `/var/lib/lifehub/`（`cache.db` 为可重建缓存，无需迁移）：
   ```bash
   scp <数据仓>/.lifehub/state.db <数据仓>/.lifehub/ledger.db <数据仓>/.lifehub/agent.db <ssh-host>:/var/lib/lifehub/
   # 如本机已有文档原件库，可一并同步：
   rsync -az <数据仓>/.lifehub/vault/ <ssh-host>:/var/lib/lifehub/vault/
   ssh <ssh-host> "chown -R lifehub:lifehub /var/lib/lifehub && chmod 640 /var/lib/lifehub/*.db"
   ```
6. 在本机准备私有部署参数（已加入 `.gitignore`，绝不入库）并执行一键发布：
   ```bash
   cp deploy/deploy.env.example deploy/.deploy.env
   # 编辑 deploy/.deploy.env 填写 REMOTE_HOST / SERVER_IP / LISTEN_PORT / LOCAL_DATA_ROOT
   bash deploy/deploy.sh
   ```

## 日常更新、远程 MCP 与备份

- **日常发布**（分别推完代码仓或数据仓 git 后在本机执行）：`bash deploy/deploy.sh`
- **拉回云端备份到本地**：`bash deploy/pull-backup.sh`（先在服务器触发在线备份，再同步 `/var/lib/lifehub/backup/` 及已存在的 `vault/`、`statements/`、`reports/` 到本地 `.lifehub/cloud-backups/`；`cache.db` 永不纳入备份）
- **远程 MCP（`/mcp`）与 Agent SSE**：Nginx 模板已内置 `location = /mcp` 反代以及 `/api/v1/agent/sessions/*/messages` 无缓冲长连接 SSE 反代。如需开启远程 Streamable HTTP MCP，在 `/etc/lifehub/lifehub.env` 设置 `LIFEHUB_MCP_HTTP_ENABLED=1` 与独立强令牌 `LIFEHUB_MCP_TOKEN`（可选 `LIFEHUB_MCP_READONLY=1`）后 `systemctl restart lifehub`；本地 IDE 默认优先使用 `python -m lifehub mcp` 的 `stdio` 模式。
- **修改登录密码**：在服务器重跑 `hash-password` 更新 `/etc/lifehub/lifehub.env` 后 `systemctl restart lifehub`；如需强制踢出所有设备，可清空 `state.db` 的 `auth_sessions` 表。
- **查看服务状态与日志**：
  - `systemctl status lifehub nginx`
  - `journalctl -u lifehub -n 100 --no-pager`
  - `systemctl list-timers lifehub-backup.timer`
