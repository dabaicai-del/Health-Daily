# 数据模型：JSON 是事实，表是镜像

## 一句话

`user_state.payload` 存整块业务状态 JSON（唯一事实），`events` / `tasks` / `observations` /
`product_events` 是每次请求结束时刷新的**查询镜像**。读主链路走 JSON，按时间范围查、
聚合、产品指标走表。

## 为什么不是"全拆表"

事件被确认要建任务、任务完成要结算积分、积分影响等级 —— 这些是**跨对象的原子操作**。
拆成散表就得在事务里维护一致性，等于把内存里的业务逻辑在 SQL 里重写一遍。
初赛真正要的是「重启不丢」「换账号不串」，整块 JSON 用最小改动就拿到了。

所以分两步走：**先把可查询的派生数据镜像出来，等某块读写真的成为瓶颈，再把那块事实迁到表里**。
迁移期间两边永远一致，因为镜像在同一个请求周期内写、且是整表替换。

## 表

| 表 | 主键 | 写入方式 | 用途 |
|---|---|---|---|
| `users` | `user_id` | 直写 | 账号 |
| `user_state` | `user_id` | 整块覆盖 | **业务事实** |
| `events` | `(user_id, event_id)` | 整表替换 | 按时间查事件、episode、产品指标 |
| `tasks` | `(user_id, task_id)` | 整表替换 | 按状态查任务 |
| `observations` | `(user_id, at, behavior)` | 只追加 | 按小时/天聚合观测 |
| `product_events` | 自增 id | 只追加 | 产品漏斗（展示/确认/纠正/采纳/完成/打开） |

`events.payload` / `tasks.payload` 保留原始 JSON：表只暴露**查询需要的那几列**，
其余字段不急着定 schema —— 加字段不用改表，也不怕线上旧数据缺列。

## 写入时机与幂等

- `StateBinder.persist()`：先 `put_state`（写 JSON），再 `sync_derived`（刷镜像）。
  镜像失败不回滚业务数据 —— 报表少一行是小事，接口挂了才是事故。
- 事件/任务：每次同步先删后插，数量小、天然幂等，不用维护"更新钩子"。
- 观测：以 `MAX(at)` 为水位只补新行。状态里只留最近 10000 条，裁剪掉的历史在表里仍然保留 ——
  这也是"镜像是派生数据"的一个例外：它比事实更完整，删除只发生在重置时。
- `POST /demo/reset`：JSON 与镜像一起清空，避免报表拿着上一场演示的数据说话。
  **例外是 `product_events`**：漏斗记的是"这个账号累计做过什么"，跨演示次数累计才有意义，
  重置不抹掉它。

## 产品漏斗

`product_events` 是六条产品行为（打开/看到/确认/纠正/采纳/完成）的追加日志，
由 `GET /metrics/product` 读成计数。口径、为什么只报计数不报比例，见
[`api.md`](api.md) 的 `/metrics/product` 一节。

## 查询示例

```sql
-- 今天按小时统计观测
SELECT substr(at, 12, 2) AS hour, COUNT(*) FROM observations
WHERE user_id = ? AND at >= '2026-12-13' AND at < '2026-12-14'
GROUP BY hour ORDER BY hour;

-- 漏斗计数（不报百分比：单用户下 1/1 也是 100%）
SELECT name, COUNT(*) FROM product_events
WHERE user_id = ? AND at >= ? GROUP BY name;
```

## 已知边界

- 镜像目前**不参与任何判定**：置信度、预算、episode 冷却仍走内存。表是旁路，不是主链路。
- 单进程假设没变：SQLite + 进程内锁，`uvicorn --workers 1`。
- 连接必须显式关闭（`store.connection()`）。`with sqlite3.connect(...)` 只提交事务不关连接，
  Windows 上会一直占着 `.db` 与 `-wal` 文件。
