# 用自己的视频测试行为识别

这份说明给拿到仓库、想用自己家宠物视频做离线评测的同学。目标是先验证链路，并观察自己家画面上的误报和漏报；**它不代表产品级准确率，也不能替代人工标签复核**。

视频只在本机处理。请把素材放在仓库外，不要提交视频、截图或文件清单到仓库，也不要上传到公开网盘。

## 1. 准备环境

只需要 Python 和 ffmpeg，不需要启动前端、后端，也不需要 API Key。

建议使用 Python 3.12，并在虚拟环境中操作：

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1            # macOS / Linux: source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python -m pip install -r backend/requirements-ml.txt
```

`requirements-ml.txt` 会安装 CPU 版 torch 和 torchvision，体积较大；已有 GPU 版 torch 的环境可以跳过这一步。

确认 ffmpeg 可用：

```powershell
ffmpeg -version
```

如果没有 ffmpeg：

- Windows：安装 ffmpeg 并重新打开终端，或放到 `C:\ffmpeg\bin\ffmpeg.exe`；
- macOS：`brew install ffmpeg`；
- Linux：`sudo apt install ffmpeg`。

## 2. 获取猫模型包

模型权重不在仓库中，需要从发布页获取。发布包会按 `assets/edge-experimental/manifest.json` 校验 SHA-256。

PowerShell：

```powershell
$env:PAWNEWS_ASSET_MANIFEST = "$PWD/assets/edge-experimental/manifest.json"
python scripts/fetch_assets.py --base-url https://github.com/dabaicai-del/Health-Daily/releases/download/pilot-2026-12-17
```

macOS / Linux：

```bash
PAWNEWS_ASSET_MANIFEST="$PWD/assets/edge-experimental/manifest.json" \
python scripts/fetch_assets.py --base-url https://github.com/dabaicai-del/Health-Daily/releases/download/pilot-2026-12-17
```

成功后应出现 `models/behavior-cat4-cpu/model.pt`。如果发布页打不开，可向维护者索取 `pawnews-edge-experimental-2026-12-15.zip`，按上面的方式设置 `PAWNEWS_ASSET_MANIFEST` 后使用：

```powershell
python scripts/fetch_assets.py --from <放压缩包的目录>
```

首次运行还会下载 COCO 检测器权重（torchvision 默认缓存），需要联网。模型是实验版本，不要据此对外宣称识别准确率。

## 3. 录视频并分目录

先用 **10–15 段**视频跑通第一轮（每类 2–3 段），每段 **5–15 秒**；第一轮跑顺后可以扩到 15–25 段（每类 3–5 段）。放在仓库外一个目录中，子目录名就是人工标签：

```text
<素材目录>/
  grooming/   舔毛：低头舔身体或爪子
  eating/     进食：碗、盘子或地面食物前持续低头
  active/     活动：走动、攀爬、玩耍
  resting/    休息：趴卧、睡觉
  none/       画面里没有猫（空镜、只有人）
```

每类先放 2–3 段，尽量覆盖不同机位、光照和距离。至少包含：

- 一段「舔毛但没有碗」；
- 一段「碗边进食」；
- 一段没有猫的空场景。

标签必须自己看视频标，不要用模型输出反推标签；有两个人时最好交叉复核。不要把家里人或未同意的第三方画面录进去。

## 4. 运行

批量评估（不提交事件）：

```powershell
$env:PYTHONIOENCODING = "utf-8"
python scripts/eval_cat_clips.py --dir <素材目录> --max-frames 8
```

它会逐个片段输出帧级决策分布和“会建事件”的模拟结果，并按标签汇总。重点关注：

- `grooming` 是否被判成 `eating` 或 `post`；
- `resting` 是否被误报成活动或进食；
- 低置信度真实进食是否被 `no_container` 拦掉；
- `none` 和空场景是否产生 `post`。

同一批片段可以用不同的阈值各跑一次，比较门控取舍。例如：

```powershell
python scripts/eval_cat_clips.py --dir <素材目录> --max-frames 8 --threshold 0.6
python scripts/eval_cat_clips.py --dir <素材目录> --max-frames 8 --threshold 0.7
python scripts/eval_cat_clips.py --dir <素材目录> --max-frames 8 --threshold 0.8
```

记录每个阈值下 `post`、`no_container`、`no_animal`、`experimental` 和“会建事件”的变化；这是为了看误报与漏报的取舍，不是挑一个最好看的数字。

想先看单个视频或 RTSP 流时：

```powershell
python scripts/edge_runner.py --source <视频路径或 RTSP 地址> --max-frames 20
```

默认只推理并打印，不会提交事件。`grooming/resting` 是实验标签，不会生成照护事件。

## 5. 回传结果

请把以下内容发给维护者：

- 使用的仓库提交号、模型包版本、Python/torch/ffmpeg 版本、是否人工复核；
- 五类各多少段，猫的品种/毛色、机位、光照、距离等条件；
- `eval_cat_clips.py` 的完整输出，或每个片段的实际标签与模型判定/决策；
- 典型误判片段名和对应帧数；
- 空场景是否触发事件，以及 `no_animal` 或 `no_container` 的分布；
- 如果做了阈值扫描，附每个阈值下的完整输出和对比表。

不要回传原始视频，除非明确约定并确认隐私边界。第一轮样本量小，只能说明“这批视频上的表现和主要错误模式”，不能直接外推到所有猫和家庭。

更完整的采集与评测口径见 [`cat-retrain.md`](cat-retrain.md) 和 [`eval-protocol.md`](eval-protocol.md)。
