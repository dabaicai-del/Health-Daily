# 设计资产目录

```
docs/assets/
  sources/   原始出图、设计稿
  rig/       运行时切片归档
  palette/   色板对照图与对比度表
  states/    姿态、花色、空态插图与页面截图
```

## 各目录

| 目录 | 内容 | 说明 |
|---|---|---|
| [sources/](sources/) | 原始立绘、姿态源图、Editorial 设计参考 | 只放生成前的原始素材和设计稿，不放运行时切片 |
| [rig/](rig/) | head / body / tail 分层切片、可转圈序列帧 | 与 `frontend/public/avatars/rig` 保持镜像；运行时以 `frontend/public` 为准 |
| [palette/](palette/) | A/B/C 色板对照图、六页浅深截图、[对比度实测表](palette/contrast.md) | 截图按完整页面高度截取 |
| [states/](states/) | 六态对照、花色对照、三张空态插图、旧版页面截图 | 状态图是静态评审帧，运行时由 CSS 关键帧驱动 |

## 入库规则

- **源图和运行时切片入库**：`sources/` 保留生成前原图，`rig/` 保留可直接上线的三张互斥切片与可转圈序列帧。
- **中间产物不入库**：临时截图、切片调试帧、浏览器缓存、未采用的候选图不进入 `docs/assets`。
- 运行时真实路径仍是 `frontend/public/avatars/`；`docs/assets/rig/` 是设计归档镜像，更新切片时两处同步。
- 花色、空态、状态图等评审素材分别收在 `states/` 下，不散落在 `docs/assets` 根目录。


## 交付索引

| 交付项 | 位置 |
|---|---|
| A/B/C 三套配色 + 深色映射 | [palette/](palette/)，对照图 `palette-a/b/c.png` |
| 六页浅色 / 深色截图 | [palette/screens/](palette/screens/)，共 36 张 |
| 对比度实测表 | [palette/contrast.md](palette/contrast.md) |
| 4–6 套花色对照图 | [states/coats/](states/coats/)，猫 5 套、狗 5 套 |
| 六态视觉对照表 | [states/README.md](states/README.md) |
| 孵化出图审美清单（5 条） | [../hatch-checklist.md](../hatch-checklist.md) |
| 三张空态插图 | [states/empty-states.png](states/empty-states.png) |
| 原始出图 / 设计稿 | [sources/](sources/) |
| 运行时切片归档 | [rig/](rig/) |
