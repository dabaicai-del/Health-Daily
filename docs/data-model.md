# 数据模型：事实在表里，JSON 只剩 UI 状态

## 一句话

`events` / `tasks` / `observations` 的本体在 SQLite 表里；`user_state.payload` 只存
**UI 与运行状态**（形象、宠物、计数器、日程、提醒、装扮）。`product_events` 是只追加的产品漏斗。

## 为什么最终是这样

原来所有业务状态是一整块 JSON。它用最小改动拿到了「重启不丢」「换账号不串」，
但按时间范围查、聚合、保留策略、产品指标都做不了 —— 而这些是产品要讲的东西。

迁移分两步，不是一次重写：

1. **先双写 + 镜像**（`97073ca`）：JSON 仍是事实，表是可查询的派生数据。
   这一步不改变任何读路径，风险最低。
2. **再搬事实**（本轮）：写路径改成「先写表，成功后才从 JSON 里剥掉这三个字段」；
   读路径在 JSON 里**没有这个键**时从表还原。路由代码一行没改。

第 2 步的关键是"缺键才算数"：`payload` 里没有 `events` 键 ⟶ 从表读；
有键（哪怕是空数组）⟶ 是老库或上次写表失败的兜底，以 JSON 为准。
拿"数组为空"去判断会读到上一场的残留。

## 写入顺序与失败兜底

```
persist():
  ok = sync_derived(user, state)      # 1. 写表（整表替换 + position）
  put_state(user, state, strip=ok)    # 2. 成功才剥，失败写全量
```

表写失败时 JSON 保留全量：暂时冗余，但**不丢数据**。反过来（先剥后写）一次磁盘抖动
就会把用户的事件蒸发掉。

`reset()` 先清表再写空状态，否则下次读取会把"上一场演示"的事件捞回来。

## 表

| 表 | 主键 | 写入方式 | 用途 |
|---|---|---|---|
| `users` | `user_id` | 直写 | 账号 |
| `user_state` | `user_id` | 整块覆盖 | **UI 与运行状态**（不含事件/任务/观测） |
| `events` | `(user_id, event_id)` | 整表替换 | 按时间查事件、产品指标 |
| `tasks` | `(user_id, task_id)` | 整表替换 | 按状态查任务 |
| `observations` | `(user_id, at, behavior)` | 只追加（按 `MAX(at)` 水位） | 按小时/天聚合、行为片段 |
| `product_events` | 自增 id | 只追加 | 产品漏斗 |

`events` / `tasks` 的 `payload` 保留整条记录，查询再多也只暴露需要的列 —— 加字段不用改表。
`position` 保存内存里的顺序（事件新的在前、任务是插入序），重启后顺序不变。

## 仍然留在 JSON 里的小体量状态

`anomalies`、`reminders`、`schedule`、`purchased_decorations`、各种计数器、`avatar`、`pet`。
它们体量小、只按"当前状态"读、没有按时间范围查询的需求；等真需要再做同样的搬迁。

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

- 单进程假设没变：SQLite + 进程内字典/锁，`uvicorn --workers 1`。多实例必须把事务下沉到库。
  **启动时用文件锁（`pawnews.db.lock`）拦住第二个后端进程**，拿不到锁直接退出并给出说明 ——
  两个进程各持一份内存状态写同一个库，症状是"数据偶尔丢"，比启动失败难查得多。
- 连接必须显式关闭（`store.connection()`）。`with sqlite3.connect(...)` 只提交事务不关连接，
  Windows 上会一直占着 `.db` 与 `-wal`。
- 老库第一次读到的是老格式 JSON，随后一次写回即完成迁移；`position` 列由 `_migrate()` 补。
