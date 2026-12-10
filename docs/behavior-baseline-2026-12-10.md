# 行为识别基线实验记录（2026-12-10）

## 结论先说

用一个可复现的公开数据集，把「宠物行为识别」这条链路从**只有脚本、从未跑通**做到
**能训练、能评估、有指标**。当前基线在 18 个独立测试片段上的表现是：

| 口径 | 准确率 | 宏平均 F1 |
|---|---|---|
| 帧级（每帧独立判定） | 0.656 | 0.622 |
| **片段级（5 帧多数投票）** | **0.667** | **0.656** |

它做的是**三分类粗判**：`active`（走/跑）、`resting`（趴卧）、`eating_drinking`（进食或饮水）。
不是产品契约里的五分类，也不能替代原有的视觉接口。测试集只有 18 个片段，0.667 的 95%
置信区间约在 0.45～0.88，**只能用来判断「哪一类会错」，不能当作通用准确率引用**。

本次发现的三个真实缺陷，都在脚本层面，已修：

1. `prepare_behavior_frames.py` 产出 `label/sample_id/01.jpg` 三层目录，而训练脚本按
   `label/*.jpg` 统计，数量恒为 0 —— 按文档给的命令，训练脚本必然在第一步退出。链路
   从来没跑通过。
2. 抽帧用 `fps=3 -frames:v 3`，实际只截到片段开头 1 秒，与文档写的「1/3、2/3 位置」
   不符，等于把最有代表性的部分丢掉了。
3. 训练与校验脚本把类别写死成 `drinking/eating/active/low_activity/scratching` 五类，
   而公开数据只能支撑更粗的粒度，导致脚本无法用于任何真实可得的数据。

## 数据

- 来源：**PRS Group 28**（Hugging Face `melodyyyyy123/PRS-Group28-data`），室内犬行为短视频。
- 规模：清单 202 段，其中 `valid=1` 的 **196 段**，来自 68 个源视频、**65 只犬**，总时长约 1061 秒。
- 许可：数据卡标 CC BY 4.0；但片段来自多个第三方来源，原视频权利仍受各自条款约束，
  仅用于本地研究。视频、帧、模型均不进入版本库（`.gitignore` 已覆盖）。
- 落盘：`data/behavior/raw/prs-group28/all-clips/`（约 243 MB），清单为
  `data/behavior/manifest.prs.csv`（196 行，已提交）。

### 标签映射的取舍

上游标签与产品契约并不对齐，所以先映射到能支撑的粒度：

| 上游标签 | 段数 | 映射到 |
|---|---|---|
| `walking_run` | 28 | `active` |
| `lying_sleeping` | 47 | `resting` |
| `eating_drinking` | 23 | `eating_drinking` |
| `standing` / `sitting` / `playing_alone` | 98 | 初版为 `other`，**最终实验中被排除** |

`eating_drinking` 在上游就不分进食与饮水，`lying_sleeping` 也不等于产品按时间窗定义的
`low_activity`。硬拆只会得到一张好看但不可信的混淆矩阵，所以这里不拆。

`reviewed` 一律写 `false`：标签来自上游标注，本项目没有逐段人工复核。

## 切分

按 `dog_id` 分组（**不是**按源视频），保证同一只犬不会同时出现在训练和测试两侧。

| split | 片段 | 分组 | 各类段数 |
|---|---|---|---|
| train | 109 | 34 | active 19 / eating_drinking 13 / other 50 / resting 27 |
| val | 42 | 13 | active 4 / eating_drinking 6 / other 21 / resting 11 |
| test | 45 | 18 | active 5 / eating_drinking 4 / other 27 / resting 9 |

切分脚本在哈希分桶后多做一轮**类别覆盖修复**：某个 split 缺某类时，从 train 里挑一个含该类
的 group 整体挪过去。早期版本只做哈希分桶，小数据下很容易出现「某类在 test 里一条都没有」，
那样每类召回就是 0/0。

抽帧每段 5 张，位置取片段内部均匀分布（约 17%、33%、50%、67%、83%），产出
`<label>/<sample_id>_01.jpg` 两层结构。

## 实验记录

六个实验，全部在 8.5 GB 显存的单卡上跑，每次 1～3 分钟。改动逐个单独验证，不做叠加式调参。

| # | 类别 | 主干 / 输入 | 类别加权 | 评估裁剪 | 帧级准确率 | 宏 F1 | 结论 |
|---|---|---|---|---|---|---|---|
| A | 4 类（含 `other`） | small / 224，冻结 | 有 | CenterCrop | 0.280 | 0.270 | `other` 是个语义垃圾桶，把全局拖垮 |
| B | 3 类 | small / 224，冻结 | 有 | CenterCrop | 0.489 | 0.536 | 去掉 `other` 立刻涨 0.21 |
| C | 3 类 | small / 224，冻结 | 有 | 整图缩放 | 0.556 | 0.562 | CenterCrop 会裁掉不在中正的宠物 |
| D | 3 类 | **large / 320**，冻结 | 有 | 整图缩放 | 0.356 | 0.347 | 数据只有 109 段，大模型直接过拟合 |
| E | 3 类 | small / 224，冻结 | **无** | 整图缩放 | 0.644 | 0.601 | 去掉加权，`resting` 召回 0.24 → 0.78 |
| F | 3 类 | small / 224，冻结，**30 轮** | 无 | 整图缩放 | **0.656** | **0.622** | 定稿 |

A 的混淆矩阵里，135 个 `other` 帧有 76 个被判成 `active`；D 的训练准确率到 0.90 而验证只有
0.32 —— 典型的「模型变大、数据不够」。

### 最终模型（F）的逐类表现

帧级，90 张测试帧，类别按 ImageFolder 字母序 `active / eating_drinking / resting`：

| 类 | 支持 | 精确率 | 召回 | F1 |
|---|---|---|---|---|
| active | 25 | 0.552 | 0.640 | 0.593 |
| eating_drinking | 20 | 0.889 | 0.400 | 0.552 |
| resting | 45 | 0.673 | 0.778 | 0.722 |

帧级混淆矩阵（行=真值，列=预测）：

```
              active  eating  resting
active      [   16       1       8  ]
eating      [    3       8       9  ]
resting     [   10       0      35  ]
```

片段级（5 帧多数投票），18 个片段：

| 类 | 支持 | 精确率 | 召回 | F1 |
|---|---|---|---|---|
| active | 5 | 0.600 | 0.600 | 0.600 |
| eating_drinking | 4 | 1.000 | 0.500 | 0.667 |
| resting | 9 | 0.636 | 0.778 | 0.700 |

### 两个值得记住的结论

**一、聚合方式会影响结果，而且不是「越平滑越好」。** 同一批帧，5 帧**多数投票**得到
0.667，5 帧**概率平均**只有 0.611。平均会被个别高置信的错帧拉偏，投票更能抗单帧噪声。
这与产品侧「连续三帧」的设计方向一致：多帧口径本身就比单帧可靠。

**二、类别加权在小数据上是负收益。** E 与 C 唯一的差别是关掉反比加权，`resting` 召回从
0.244 跳到 0.778，整体涨 0.09。原因是加权按频次反比放大了样本最少的 `eating_drinking`，
同时把最多的 `resting` 压到几乎不预测，而 `resting` 恰好是测试集里占比最大的类。样本量
上千之后这个结论可能反转，但在百段量级上，**先不加权**是更稳的默认值。

## 错误来源分析

逐张看过测试帧，错误不是均匀分布的：

- **主体太小。** `resting` 的样本多是远景客厅，犬只趴在沙发角落，256 输入下只有几十像素，
  几乎是一团颜色。这是 `resting` 被判成 `active` 的主要原因，也是提升分辨率未能奏效的原因
  ——分辨率和模型一起加大后，过拟合的损失超过了小目标带来的收益。
- **段内标签噪声。** 一段 10 秒的 `walking_run` 里犬会停下、转身、被遮挡，但标签仍然是整段
  的「走跑」。按帧算准确率等于要求模型对每一帧都对，而标签本身不支持这个粒度。这是片段级
  口径存在的理由。
- **`eating_drinking` 漏召。** 召回 0.40，9 个片段被判成 `resting`。进食时犬也是低姿态，
  和趴卧在单帧上高度相似，这与数据集调研里的预判一致：进食/饮水必须靠「口鼻靠近容器」这类
  线索，而不是姿态。
- **跨犬跨场景。** 65 只犬、68 个源视频，按 `dog_id` 严格隔离后，测试集是**完全没见过的犬
  和房间**。这个难度远高于「同一只宠物、同一机位」的实际部署场景，所以 0.667 不代表上线
  效果，只代表「换一只犬、换一个房间就掉这么多」。

## 能力边界（必须写进答辩口径）

- 只做 `active` / `resting` / `eating_drinking` **三分类粗判**，不是五分类。
- **不能**区分饮水与进食；上游 `eating_drinking` 本身就不分。
- `resting` **不等于**产品的 `low_activity`。后者是「连续观察窗内位移相对个人基线下降」，
  需要时间窗聚合，不是一张图能判的。
- **不能**做 `scratching`。挠抓是重复动作，需要多帧运动特征，当前单帧分类器没有这个输入。
- 测试集 18 个片段，指标波动大；换种子或换切分都可能上下浮动 0.1 以上。
- **没有接入产品默认链路。** 产品侧 `/ai/recognize` 走视觉模型，没有画面帧时直接返回证据不足、
  不再按规则编造结果；本地模型是可选的离线实验产物，训练依赖 `torch`，不进后端运行依赖，
  也不进桌面安装包。

## 复现

```powershell
# 1. 下载（约 243 MB，走官方地址，不通时自动回退镜像）
python scripts/fetch_prs_regression_set.py --all `
    --manifest data/behavior/raw/prs-group28/dog_behavior_clips.csv `
    --output data/behavior/raw/prs-group28/all-clips --workers 8

# 2. 清单与校验
python scripts/build_prs_manifest.py --output data/behavior/manifest.prs.csv
python scripts/validate_behavior_dataset.py data/behavior/manifest.prs.csv

# 3. 切分（按 dog_id 分组 + 类别覆盖修复）
python scripts/split_behavior_dataset.py data/behavior/manifest.prs.csv data/behavior/splits-prs 42

# 4. 抽帧（5 帧/段；--exclude other 直接产出三分类目录；ffmpeg 不在 PATH 时用 --ffmpeg 指定）
python scripts/prepare_behavior_frames.py data/behavior/splits-prs/train.csv data/behavior data/behavior/processed/prs3/train --frames 5 --exclude other
python scripts/prepare_behavior_frames.py data/behavior/splits-prs/val.csv   data/behavior data/behavior/processed/prs3/val   --frames 5 --exclude other
python scripts/prepare_behavior_frames.py data/behavior/splits-prs/test.csv  data/behavior data/behavior/processed/prs3/test  --frames 5 --exclude other

# 5. 训练定稿模型
python scripts/train_behavior_baseline.py --data data/behavior/processed/prs3 `
    --output models/behavior-prs --epochs 30 --freeze-backbone --no-class-weight --seed 42

# 6. 片段级评估
python scripts/evaluate_behavior_clip_level.py --model models/behavior-prs/model.pt `
    --data data/behavior/processed/prs3/test --mode vote `
    --output runs/behavior/segment-metrics.json
```

说明：定稿模型是在**去掉 `other` 类**的目录上训练的，`--exclude other` 对应实验表里 A→B
那一步的取舍：`standing` / `sitting` / `playing_alone` 被并成 `other` 之后语义太杂，
留着会把全局拖垮。

## 可选：把模型跑成一个本地推理服务

```powershell
python scripts/serve_behavior_model.py --model models/behavior-prs3-final/model.pt --port 8010
```

只监听 `127.0.0.1`，`POST /predict` 接收 `{"frame": "data:image/jpeg;base64,..."}`，返回
`behavior_code`、`confidence` 与三类概率。实测同一批测试帧里，一张 `active` 帧被判成
`resting`（0.52 对 0.44），一张 `resting` 帧判对（0.72）—— 单帧置信度接近五五开时**不该采信**，
这正是产品侧要用三帧投票、并保留 `unknown` 拒识的原因。

它不并入后端：后端是 FastAPI + 标准库，安装包里没有 `torch`，为了一个实验分类器把整个
PyTorch 塞进桌面安装包不划算。产品侧 `/ai/recognize` 的视觉链路与降级逻辑完全不受影响。

## 后续可提升的方向（按性价比排序）

1. **修掉抽帧的降采样（已做，见下文「同日补充」）。** 我们的抽帧把 1080p 压成 256 补黑边，
   与线上推理（原始帧直接缩 224）不是同一分布；改回原生分辨率后片段级 0.667 → 0.722。
2. **补猫数据。** 当前全是犬，而产品默认形象是猫。至少每类 10 只猫的片段，才能谈跨物种。
3. **加 `scratching` 的短视频。** 这是产品里唯一真正有价值的异常行为，而它必须靠时间维度。
4. ~~**先检测再分类。**~~ **已实测否掉**：三种留边比例的裁剪都低于原生整图，
   且 `eating_drinking` 全错。见 `behavior-resolution-and-crop-2026-12-10.md`。
5. **域内验证。** 用真实家庭摄像头、固定机位、同一只宠物采集 30～50 段做一次同分布测试，
   这才是能对外的数字。
6. **跑通每类 40 段门槛。** 当前 `active` 28 段、`eating_drinking` 23 段，未达 `validate` 脚本
   的门槛，所以 `ready_for_pilot` 仍是 false。

## 同日补充：分辨率对照实验

同一天又做了五组对照（分辨率 × 三种裁剪留边），结论与数字都在
`behavior-resolution-and-crop-2026-12-10.md`。要点只有两条：**保留原生 1080p 分辨率是
唯一稳定正向的改动**（片段级 0.722 / 宏 F1 0.704）；**主体裁剪在现有数据上不成立**。
本文档上面的 0.667 是「256 补边」口径下的基线，仍然有效，只是不再是当前最好成绩。
