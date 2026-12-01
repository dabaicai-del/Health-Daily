# 原始素材

生成前原图与设计稿。这里的文件不参与前端运行时加载。

## avatars/

| 文件 | 用途 |
|---|---|
| `cat-orange-raw.png` | 橘白猫原始出图，作为 head / body / tail 切片输入 |
| `dog-corgi-raw.png` | 柯基原始出图 |
| `pose-back-true.png` | 背面姿态原始参考 |
| `pose-dog-back.png` | 狗背面姿态参考 |
| `pose-dog-side.png` | 狗侧面姿态参考 |
| `pose-side-profile.png` | 侧面全身姿态参考 |

运行时切片在 `frontend/public/avatars/rig/`，归档副本见 [`../rig/`](../rig/)。

## editorial/

| 文件 | 用途 |
|---|---|
| `reference.png` | 刊头装饰 / 栏目编号 / 图注 / 图标规则参考图 |
| `README.md` | 对应实现说明 |

规则：原始出图、设计稿、参考图放这里；切片后的运行时图层不放这里，统一进 `../rig/`。
