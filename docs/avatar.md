# 虚拟形象方案（定稿）

定稿日期：2026-12-12。本文记录"形象长什么样、为什么不再往下做"，避免后续重复试验。

## 结论

- **主视觉用 `stage3d` 六态静态立绘**：离线生成的 3D 质感图，按状态切换，配合 CSS 微动效。
- **不做运行时 3D，不做骨骼绑定。** 当前阶段"静态立绘 + 淡入 + 呼吸动效"已足够传达"它在做什么"。
- **骨架形象 `AvatarSprite` 降级保留**：只在"换装扮 / 专属皮肤"场景使用，不再作为主视觉。

## 资产清单

| 路径 | 规格 | 体积 | 用途 |
|---|---|---|---|
| `frontend/public/avatars/stage3d/{cat,dog}-{idle,eating,sleeping,playing,alert,abnormal}.webp` | 768×768 | 12 张，840KB | 今日页主视觉、形象展示页默认模式 |
| `frontend/public/avatars/rig/stage3d-{cat,dog}-{front,side,back}.webp` | 768×768 | 6 张 | 三维展示（转圈） |
| `frontend/public/avatars/rig/pokemon-*.webp` | 1024×1024 | 9 张 | 骨架形象的部件贴图 |
| `frontend/public/avatars/pose-*.webp` | — | 6 张 | 姿态图集（展示页对比模式） |

渲染管线脚本在 `scripts/avatar3d/`，源图与试验产物在 `runs/avatar3d/`（已 gitignore）。

## 为什么不做骨架（实测记录）

`runs/avatar3d/glb/` 下的 GLB 由混元 image-to-3D 产出，解析结果：

| 文件 | 体积 | 三角面 | skins | animations |
|---|---|---|---|---|
| cat-front.glb（原始） | 54.5 MB | 499,806 | 0 | 0 |
| cat-hq-webp.glb（高画质档） | 6.5 MB | 199,920 | 0 | 0 |
| cat-final.glb（均衡档） | 0.6 MB | 59,976 | 0 | 0 |

- `skins=0` 表示没有关节树、没有蒙皮权重；`animations=0` 表示没有任何动画曲线。它不是"骨架没调好"，是这一步根本没有产出骨架。
- 单张图重建在原理上推不出关节位置，重跑也无法复用，因为每次拓扑都是新的。
- 补骨架的三条路都试过估算，均不划算：
  - **Tripo Rigging**：四足 `quadruped`，20 credits/模型（约 $0.25），但免费版导出仅限 H2.5、商用需 $5/月；权重靠 AI 猜，尾巴耳朵需手修。
  - **Sketchfab CC-BY 现货**：免费且自带骨骼动画，但风格写实、需署名，与现有 Q 版美术不是一套。
  - **Blender 手绑**：四足无现成 Rigify 模板，每只 2～4 小时。
- 结论：本周不做。等产品形态稳定、形象需要真正"动起来"时再启动，入口在下方"升级路径"。

## 已实现的微动效

`frontend/src/styles/polish.css` 中 `.stage3d*` 规则：`idle` 呼吸缩放、`playing` 弹跳、`sleeping` 的 zzz 浮动，全部包在 `prefers-reduced-motion` 媒体查询内。

## 已知缺口

1. **装扮会让形象"换脸"**：`Today.tsx` 在 `decorations.length > 0` 或存在专属皮肤时回退到 `AvatarSprite`，同一只宠物突然变成另一种画风。三个选项待定：
   - a) 接受（装扮是次要功能）
   - b) 在 `stage3d` 图上叠加固定位置的挂件层（帽子、围巾），保留一套画风
   - c) 装扮只作用于实时小窗与装扮页，主页始终用 `stage3d`
2. **状态切换是换图**：只有 180ms 淡入，没有跨状态过渡（比如从趴到站）。在当前美术下可接受。

## 升级路径（真要做时照此走）

1. 取 `runs/avatar3d/glb/cat-hq-webp.glb`（6.6MB，199,920 面）作为输入。
2. Tripo Studio 的 Rigging 模块，`Model type = quadruped`，导出时勾选 skeleton 与 animations，输出 GLB。
3. 至少补 `idle` / `walk` / `eat` 三段循环，尾耳做 spring bone 次级运动。
4. 前端 `three` + `AnimationMixer`，状态机用 0.3s crossfade；`AvatarStage3D` 保留为不支持 WebGL 时的降级。
