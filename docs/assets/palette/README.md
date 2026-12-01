# A / B / C 配色方案交付物

生成日期：2026-11-30
截图环境：本地演示数据（`VITE_USE_MOCK` 默认开启），视口宽 1440px，按页面完整高度截取。

## 文件

| 文件 | 内容 |
|---|---|
| `palette-a.png` | A · 玉筏 / 绛绯：浅色 + 深色色板对照、角色色与派生变量、样例 UI |
| `palette-b.png` | B · 熔岩 / 深灰绿：同上 |
| `palette-c.png` | C · 雾霭蓝 / 柔柠黄：同上 |
| [`contrast.md`](contrast.md) | A/B/C × 浅/深共 6 个主题块的对比度实测表 |
| `screens/` | 3 套方案 × 浅/深 × 6 页，共 36 张截图 |

## 六页截图

| 页面 | A 浅 | A 深 | B 浅 | B 深 | C 浅 | C 深 |
|---|---|---|---|---|---|---|
| 今日 | [today](screens/a-light/today.jpg) | [today](screens/a-dark/today.jpg) | [today](screens/b-light/today.jpg) | [today](screens/b-dark/today.jpg) | [today](screens/c-light/today.jpg) | [today](screens/c-dark/today.jpg) |
| 事件 | [events](screens/a-light/events.jpg) | [events](screens/a-dark/events.jpg) | [events](screens/b-light/events.jpg) | [events](screens/b-dark/events.jpg) | [events](screens/c-light/events.jpg) | [events](screens/c-dark/events.jpg) |
| 任务 | [tasks](screens/a-light/tasks.jpg) | [tasks](screens/a-dark/tasks.jpg) | [tasks](screens/b-light/tasks.jpg) | [tasks](screens/b-dark/tasks.jpg) | [tasks](screens/c-light/tasks.jpg) | [tasks](screens/c-dark/tasks.jpg) |
| 异常 | [anomaly](screens/a-light/anomaly.jpg) | [anomaly](screens/a-dark/anomaly.jpg) | [anomaly](screens/b-light/anomaly.jpg) | [anomaly](screens/b-dark/anomaly.jpg) | [anomaly](screens/c-light/anomaly.jpg) | [anomaly](screens/c-dark/anomaly.jpg) |
| 计划 | [schedule](screens/a-light/schedule.jpg) | [schedule](screens/a-dark/schedule.jpg) | [schedule](screens/b-light/schedule.jpg) | [schedule](screens/b-dark/schedule.jpg) | [schedule](screens/c-light/schedule.jpg) | [schedule](screens/c-dark/schedule.jpg) |
| 宠物 | [pet](screens/a-light/pet.jpg) | [pet](screens/a-dark/pet.jpg) | [pet](screens/b-light/pet.jpg) | [pet](screens/b-dark/pet.jpg) | [pet](screens/c-light/pet.jpg) | [pet](screens/c-dark/pet.jpg) |

## 方案定位

- **A · 玉筏 / 绛绯**：当前基线。象牙纸底 + 深墨绿头条 + 收敛绛绯强调。
- **B · 熔岩 / 深灰绿**：推荐备选。暖白纸底 + 深灰绿主色，熔岩红只做提醒。
- **C · 雾霭蓝 / 柔柠黄**：推荐备选。冷调纸白 + 雾霭蓝主色，柔柠黄只做轨道与氛围点缀。

D / E / F 三组高饱和方案未落到界面；本次交付只包含 A/B/C。

## 预览方式

A 是默认主题。B/C 仍是备选色板，没有加入用户可见的配色切换入口，可在控制台设置：

```js
document.documentElement.dataset.palette = 'b' // 或 'c'
```

浅色 / 深色继续由现有「我的 → 外观」或 `data-theme` 控制：

```js
localStorage.setItem('theme', 'dark')
location.reload()
```

## 五条硬指标核对

| 指标 | 结论 | 说明 |
|---|---|---|
| 正文 / 次文字 / 强调色 ≥ 4.5:1；大字标题 ≥ 3:1 | ✅ 满足 | 见 [`contrast.md`](contrast.md)，全部文字组合通过 |
| 60 / 30 / 10 分配成立 | ⚠️ 定性成立，像素比例不成立 | 底色与卡片占绝大多数，抽样页面里强调色 < 1%；主色多以标题、头条块出现，实际面积达不到 30%。按“底色大面积、强调色很小面积”的视觉层级可接受，按严格像素面积不成立 |
| 全站只有一个实心主按钮颜色 | ✅ 满足 | `.btn-primary`、`.mood-btn.active`、全屏摄像头的 `.cam-fs-btn.primary` 都使用当前方案 `--accent` / `--on-accent`；本轮修掉了摄像头主按钮写死的 `#e8748a` |
| 不做渐变混色、不整站铺高饱和 | ✅ 按设计意图满足 | 没有渐变品牌色、渐变按钮或渐变文字；保留的是低透明度纸张氛围光、立绘光晕和摄像头取景遮罩。若字面禁止所有 `gradient`，则现有设计系统的氛围光和遮罩需要另行确认 |
| 切换主题时组件代码零改动 | ✅ 满足 | 主题切换只依赖 `data-theme` / `data-palette` 与 CSS 变量；A/B/C 均未改 TSX。全屏摄像头是固定暗底视觉域，主按钮已改为 token，其余取景 UI 保持固定暗色 |

## 验收口径

- 正文、次文字、强调色在底色上 ≥ 4.5:1；40px 头条编号按大字 ≥ 3:1。
- 三套浅色各有一套深色低光映射，共 6 个主题块；每块 43 个颜色 / 阴影变量一一对应。
- 组件规则不写死方案色：氛围光、头条编号、提醒 / 信息徽章都走角色 token。
- 详细数值见 [`contrast.md`](contrast.md)。
