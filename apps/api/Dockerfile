# life-hub 后端镜像（python:3.11-alpine，单进程 SQLite WAL 模式）。
# 镜像里只包含代码：
#   - 真实 YAML 源数据以只读卷挂载到 /data（:ro）；
#   - 运行期状态库、账本库、Agent 运行库、可重建缓存库、文档原件库、上传归档与邮箱原件挂载到可写卷 /state；
#   - 前端构建产物放进 apps/api/web/。
# 安全提示：容器监听 0.0.0.0 时必须在运行时显式传入 LIFEHUB_REQUIRE_AUTH=1 与 LIFEHUB_AUTH_PASSWORD_HASH（或 LIFEHUB_API_TOKEN）。
FROM python:3.11-alpine

ENV TZ=Asia/Shanghai \
    PYTHONUNBUFFERED=1 \
    LIFEHUB_DATA=real \
    LIFEHUB_DATA_ROOT=/data \
    LIFEHUB_STATE_DB=/state/state.db \
    LIFEHUB_LEDGER_DB=/state/ledger.db \
    LIFEHUB_AGENT_DB=/state/agent.db \
    LIFEHUB_CACHE_DB=/state/cache.db \
    LIFEHUB_VAULT_DIR=/state/vault \
    LIFEHUB_REPORTS_DIR=/state/reports \
    LIFEHUB_STATEMENT_DIR=/state/statements \
    LIFEHUB_WEB_DIST=/app/web

RUN apk add --no-cache tzdata \
    && adduser -D -H -s /sbin/nologin lifehub \
    && mkdir -p /app /data /state/reports /state/statements /state/vault \
    && chown -R lifehub:lifehub /state

WORKDIR /app
COPY requirements.lock ./
# 从锁文件安装确定版本；国内网络用清华镜像
RUN pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.lock

COPY lifehub ./lifehub
COPY demo ./demo
COPY web ./web

USER lifehub
VOLUME ["/data", "/state"]
EXPOSE 8787
CMD ["python", "-m", "uvicorn", "lifehub.api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8787", "--workers", "1", "--log-level", "info"]
