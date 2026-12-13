# 部署运行手册：手机要正常用，到底需不需要常开服务器

> 配套配置在 [`deploy/`](../deploy/)：`Caddyfile`、`pawnews-api.service`、
> `env.production.example`、`setup_server.sh`。字段契约见 [`api.md`](api.md)，
> 密钥原理见 [`deploy.md`](deploy.md)。

## 一、结论先给

**是的，但要说清"哪种正常用"。**

- 只在答辩笔记本上演示：**不需要**服务器。本机起后端 8000 + 前端 5173 即可，断网也能跑。
- 想在自己手机上用（同一 WiFi）：**需要那台电脑一直开着**，且必须解决 HTTPS，否则摄像头权限拿不到。
- 想给评委/同学远程用、手机随时打开：**需要一台常开的服务器 + 域名 + HTTPS**。前端静态产物和后端 API 都由它提供，后端作为 systemd 服务常驻。

一句话：**前端是静态文件，放在哪都行；后端必须有一个一直在跑的进程**，因为事件、任务、积分、SQLite 全在它手里。手机浏览器不会替你跑后端。

## 二、三种场景对照

| 场景 | 要不要常开服务器 | 前端从哪来 | 后端在哪 | 摄像头能用吗 |
|---|---|---|---|---|
| 本机答辩 | 不要 | 本机 `npm run dev` | 本机 8000 | 能（`localhost` 是安全上下文） |
| 同 WiFi 手机临时试 | 电脑要一直开 | `http://电脑IP:5173` | Vite 代理到 8000 | **不能**，`getUserMedia` 要 HTTPS；相册选图、系统拍照入口可用 |
| 公网 / 复赛 / 真实用户 | **要**，7×24 | 服务器上的 `frontend/dist`，Caddy 托管 | 服务器 127.0.0.1:8000，systemd 常驻 | 能（`https://域名` 是受信任安全上下文） |

桌面壳（`desktop/`）是第四种：它把前端产物和后端一起打包进 exe，双击自己拉起本地服务，
**不需要服务器**，但只在这台装了壳的电脑上能用，手机打不开。

**为什么同 WiFi 的 HTTP 不行**：浏览器的安全上下文规则规定 `getUserMedia` 只在
`localhost` 或 HTTPS 下可用，`http://192.168.x.x:5173` 一律拿不到权限。这不是代码 bug，
`docs/team-split.md` 与 `mobile-observation.md` 都记着这条。要临时真机测摄像头，
只有两条路：给局域网自签证书并让手机信任，或者直接用公网域名 + Caddy 自动证书。
**推荐后者**，一次配好，长期能用。

## 三、单进程是硬约束

后端是 **SQLite + 进程内字典 + 进程内锁**：事件序号、限流桶、演示状态、形象状态
都在进程内存里。所以：

- `uvicorn --workers 1`，**不能** `--workers>1`，多进程会各自持一份状态，出现串号、重复结算；
- 不要同时起两个后端实例（比如桌面壳又拉起一份、systemd 又跑一份）；
- 想扩容，先把状态搬到共享存储，再谈多 worker，而不是先加进程。

`setup_server.sh` 最后会数一遍 uvicorn 进程数，不是 1 就直接判失败。

## 四、上线前那四个洞，现在的落点

| 洞 | 状态 | 落点 |
|---|---|---|
| 没有真鉴权 | ✅ 已补 | HS256 JWT，中间件统一校验 `/api/**` |
| `/demo/reset` 无保护 | ✅ 已补 | 需登录，只重置调用者自己的数据 |
| 数据不落库 | ✅ 已补 | SQLite `pawnews.db`，按账号隔离 |
| 无限流 | ✅ 已补 | `app/ratelimit.py`，`PAWNEWS_TRUST_PROXY=1` 时按 `X-Forwarded-For` |
| **明文 HTTP** | ✅ 配置就绪，**需在服务器执行** | `deploy/Caddyfile` 自动签发 HTTPS，`setup_server.sh` 会 reload Caddy |
| **关演示登录 / 显式密钥** | ✅ 配置就绪，**需在服务器执行** | `deploy/env.production.example` 里 `PAWNEWS_DISABLE_DEMO_LOGIN=1`、必填 `PAWNEWS_SECRET`，脚本会校验非空 |

**本机默认没有被改坏**：`backend/.env.example` 仍是 `PAWNEWS_DISABLE_DEMO_LOGIN=0`，
答辩现场一键演示登录照常可用。公网开关只在 `/etc/pawnews/api.env` 里打开，
这份文件不入库、不进安装包。

## 五、部署步骤

```bash
# 1. 服务器准备（Ubuntu/Debian，学生机约 10 元/月）
#    域名 A 记录指向服务器 IP；放好仓库到 /srv/pawnews
sudo apt install -y caddy python3-venv

# 2. 前端产物：生产构建默认连真实接口（frontend/.env.production）
cd /srv/pawnews/frontend && npm ci && npm run build

# 3. 生成配置模板，填 PAWNEWS_SECRET（openssl rand -hex 32）
sudo mkdir -p /etc/pawnews
sudo cp /srv/pawnews/deploy/env.production.example /etc/pawnews/api.env
sudo chmod 600 /etc/pawnews/api.env
sudo vim /etc/pawnews/api.env

# 注意：服务器这份 api.env 与本机 backend/.env 是两份独立文件，本机配好的 Key 不会自动过去。
# 至少要填一把视觉 Key（ARK_API_KEY / DASHSCOPE_API_KEY / DEEPSEEK_API_KEY + 对应视觉模型名），
# 或按 README「只用本机基线跑通识别」配置 PAWNEWS_LOCAL_VISION_URL，
# 否则公网部署后 /ai/recognize 会返回 4101。脚本遇到两者都空会给出 WARN。

# 4. 一键配置 + 启动 + 验收
PAWNEWS_DOMAIN=api.你的域名.com sudo -E bash /srv/pawnews/deploy/setup_server.sh
```

脚本做的事：装 venv 依赖 → 校验三个必填开关 → 复制 systemd 单元（含 `--workers 1`）→
生成 Caddyfile 并 reload → 验本机与公网 `/api/v1/health` → 数进程数。
它**不会**覆盖已有的 `/etc/pawnews/api.env`，可以重复跑。

## 六、验收清单

1. `https://域名/api/v1/health` 返回 `code=0`；`/api/v1/ai/status` 不泄露 Key。
2. `https://域名` 打开是前端，刷新 `/tasks` 不会 404（`try_files` 回落 `index.html`）。
3. 手机浏览器打开，允许摄像头权限，按 [`mobile-observation-2026-12-09.md`](mobile-observation-2026-12-09.md)
   六条逐条走：相册选图、视频三帧、连续观察、切后台停止、刷新后历史保留、删除本机记录。
4. `POST /auth/demo-login` 应被拒绝（关演示登录生效），用注册/登录拿 token。
5. `systemctl status pawnews-api` 只有一个 uvicorn；重启服务后数据仍在（SQLite 落库）。
6. 厂商控制台设额度上限，这是 Key 泄露时的最后一道保险。

## 七、别忘了

- Key 只在 `/etc/pawnews/api.env` 一份，不进前端、不进桌面壳、不进安装包（原理见 `deploy.md`）。
- `PAWNEWS_SECRET` 换了或丢了，所有旧 token 立即失效——上线前生成一次并留存。
- 演示现场如果临时放宽限流，只在服务端改环境变量，别改代码。
- 常开服务器意味着要有人管：证书由 Caddy 自动续期，但系统更新、磁盘、日志仍要定期看一眼。
