# 运行时切片

这里是 `frontend/public/avatars/rig/` 的设计归档镜像。前端实际加载仍以 `frontend/public/avatars/rig/` 为准。

## 分层骨骼皮肤

每套皮肤三张 1024×1024 透明 PNG，alpha 互斥、边缘羽化：

- `pokemon-cat-{head,body,tail}.png` — 橘白猫
- `pokemon-calico-{head,body,tail}.png` — 三花猫
- `pokemon-dog-{head,body,tail}.png` — 柯基

生成方式见 `scripts/make_avatar.py`：原始立绘 → 去白底 → 归一化 → 按头/身/尾切片。

## 可转圈序列帧

- `turntable-cat-{front,side,back}.png`
- `turntable-dog-{front,side,back}.png`

## 同步约定

- 更新运行时切片后，把同名文件同步到本目录；不要在两边产生不同版本。
- 中间调试切片、未采用的候选帧不入库。
- 原始出图和设计稿在 [`../sources/`](../sources/)。
