#!/usr/bin/env bash
# 在服务器上幂等地把微光·独白跑成 HTTPS 常驻服务。
# 用法：PAWNEWS_DOMAIN=api.example.com sudo -E bash deploy/setup_server.sh
#
# 前置：Ubuntu/Debian + 已解析到本机的域名 + Caddy 已安装（脚本会提示，不擅自装系统包）。
# 只做「配置 + 启动 + 验收」，不覆盖已有的 /etc/pawnews/api.env。

set -euo pipefail

ROOT="${PAWNEWS_ROOT:-/srv/pawnews}"
DOMAIN="${PAWNEWS_DOMAIN:-}"
ENV_FILE="${PAWNEWS_ENV_FILE:-/etc/pawnews/api.env}"
DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

fail() { echo "ERROR: $*" >&2; exit 1; }
log()  { echo "== $*"; }

[ -n "$DOMAIN" ] || fail "请设置 PAWNEWS_DOMAIN=你的域名"
[ -d "$ROOT/backend" ] || fail "找不到 $ROOT/backend，请先把仓库放到 $ROOT"
[ -d "$ROOT/frontend/dist" ] || fail "缺前端产物，先在服务器上跑：cd $ROOT/frontend && npm ci && npm run build"
command -v caddy >/dev/null 2>&1 || fail "缺 Caddy，请先 apt install -y caddy"

# ---- 1. 环境变量（四洞里的两洞） ----
mkdir -p /etc/pawnews
if [ ! -f "$ENV_FILE" ]; then
  cp "$DEPLOY_DIR/env.production.example" "$ENV_FILE"
  echo "已生成 $ENV_FILE，请先填入 PAWNEWS_SECRET 再重跑本脚本"
  exit 2
fi
chmod 600 "$ENV_FILE"
grep -qE '^PAWNEWS_SECRET=.+' "$ENV_FILE" || fail "$ENV_FILE 里 PAWNEWS_SECRET 还是空；用 openssl rand -hex 32 生成"
grep -q '^PAWNEWS_DISABLE_DEMO_LOGIN=1' "$ENV_FILE" || fail "公网部署必须 PAWNEWS_DISABLE_DEMO_LOGIN=1"
grep -q '^PAWNEWS_TRUST_PROXY=1' "$ENV_FILE" || fail "在 Caddy 后面必须 PAWNEWS_TRUST_PROXY=1"

# 视觉通道提醒：本机 .env 里已配了 Key，但服务器是另一份文件，最容易漏。
if ! grep -qE '^(ARK_API_KEY|DASHSCOPE_API_KEY|DEEPSEEK_API_KEY)=.+' "$ENV_FILE" \
   && ! grep -qE '^PAWNEWS_LOCAL_VISION_URL=.+' "$ENV_FILE"; then
  echo "WARN: 没有配置任何视觉通道。公网部署后 /ai/recognize 会返回 4101「当前没有可用的视觉模型」。"
  echo "      要么填一把云端 Key，要么按 README 起本机基线并配置 PAWNEWS_LOCAL_VISION_URL。"
  echo "      只做规则降级演示可以接受，但要清楚这不是识别能力上线。"
fi

# ---- 2. Python 依赖 ----
if [ ! -x "$ROOT/backend/.venv/bin/uvicorn" ]; then
  log "创建 venv 并安装依赖"
  python3 -m venv "$ROOT/backend/.venv"
  "$ROOT/backend/.venv/bin/pip" install --upgrade pip -q
  "$ROOT/backend/.venv/bin/pip" install -r "$ROOT/backend/requirements.txt" -q
fi

# ---- 3. systemd：单进程是硬约束 ----
SERVICE_SRC="$DEPLOY_DIR/pawnews-api.service"
grep -q -- '--workers 1' "$SERVICE_SRC" || fail "单元文件丢了 --workers 1，多进程会串号"
id pawnews >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin pawnews
chown -R pawnews:pawnews "$ROOT"
install -m 644 "$SERVICE_SRC" /etc/systemd/system/pawnews-api.service
systemctl daemon-reload
systemctl enable --now pawnews-api.service

# ---- 4. Caddy：自动 HTTPS（第四洞） ----
sed "s/__PAWNEWS_DOMAIN__/$DOMAIN/g" "$DEPLOY_DIR/Caddyfile" > /etc/caddy/Caddyfile
systemctl enable --now caddy
systemctl reload caddy

# ---- 5. 验收 ----
sleep 2
LOCAL_HEALTH=$(curl -fsS http://127.0.0.1:8000/api/v1/health || true)
[ -n "$LOCAL_HEALTH" ] || fail "本机 8000 未就绪：systemctl status pawnews-api"
PUBLIC_HEALTH=$(curl -fsS "https://$DOMAIN/api/v1/health" || true)
[ -n "$PUBLIC_HEALTH" ] || fail "HTTPS 访问失败：检查域名解析与 Caddy 日志"
WORKERS=$(ps -eo args | grep -c '[u]vicorn app.main:app' || true)
[ "$WORKERS" = "1" ] || fail "检测到 $WORKERS 个 uvicorn 进程，必须是 1（状态在进程内）"

log "完成"
echo "  本机  : $LOCAL_HEALTH"
echo "  公网  : $PUBLIC_HEALTH"
echo "  前端  : https://$DOMAIN"
echo "  进程数: $WORKERS"
echo "  下一步: 用手机打开 https://$DOMAIN，按 docs/mobile-observation.md 的六条验收走一遍"
