# 宠物行为数据集调研（2026-12-08）

## 结论

本项目当前需要的不是一个“大而全”的动物数据集，而是能够支撑 `drinking`、`eating`、`active`、`low_activity`、`scratching` 五类和 `unknown` 拒识测试的家庭摄像头样本。公开数据与项目标签并不完全对齐，因此本周适合先做**小规模、可复现的模型/视觉接口评测**，不宜直接宣称完成五分类训练。

优先顺序：

1. **PRS Group 28 室内犬行为数据**：最接近家庭固定摄像头，可先抽取 20～30 段做接口评测。
2. **Oxford-IIIT Pet**：只用于猫狗检测、裁剪和画面质量/域偏移测试，不用于行为分类。
3. **Animal Kingdom / MammalNet**：作为后续行为预训练和标签映射候选，不建议本周整库下载。
4. **自采家庭样本**：补齐饮水/进食分离、挠抓和猫行为，是最终可信评测不可替代的一环。

## 1. PRS Group 28（本周首选）

- 官方托管：[Hugging Face 数据集页](https://huggingface.co/datasets/melodyyyyy123/PRS-Group28-data)
- 类型：室内犬短视频、人体—犬互动视频、骨架序列和少量姿态评估帧。
- 行为部分：202 段 MP4，约 261 MB；68 个源视频、66 只犬；每段约 1.3～10.3 秒。
- 标签：`walking_run`、`standing`、`sitting`、`lying_sleeping`、`eating_drinking`、`playing_alone`。
- 与项目映射：
  - `walking_run` → `active`
  - `lying_sleeping` → 只能作为“休息/低活动候选”，不能直接等价于项目按长观察窗定义的 `low_activity`
  - `eating_drinking` → 可测试“进食或饮水”粗识别，但无法评估两者之间的混淆
  - 其余姿态可放入 `unknown` / 非目标行为测试
- 授权：数据卡标注 CC BY 4.0；但 README 明确说明视频片段来自多个第三方来源，原视频权利仍受各自条款约束，片段仅建议用于非商业研究与教学。项目若公开再分发样本，必须逐条核对 CSV 的 `notes` 来源。
- 重要限制：规模小、只有犬；`playing_alone` 标注一致性不足；视频来源混杂。切分时必须按 `dog_id` 和 `source_video_id` 分组，不能随机按片段/帧切分，否则同一只犬和同一背景会泄漏到训练与测试两侧。

建议本周先下载 manifest，再按来源分组抽 24 段：`walking_run` 6、`lying_sleeping` 6、`eating_drinking` 6、standing/sitting/playing 6，作为当前 VLM/接口的固定回归集。暂不把这些视频提交进 Git。

## 2. Oxford-IIIT Pet（辅助数据）

- 官方来源：[Oxford VGG 数据页](https://www.robots.ox.ac.uk/~vgg/data/pets/)
- 规模：37 个猫狗品种，每类约 200 张，共 7,349 张图；带品种、头部 ROI 和像素级前景分割标注，约 800 MB。
- 授权：官方页面写明 CC BY-SA 4.0，可用于商业/研究，但原图版权仍归原权利人。
- 适用：测试宠物是否入镜、猫狗裁剪、逆光/尺度/姿态变化、普通摄像头画质退化。
- 不适用：它是静态品种/分割数据，没有行为标签，不能拿来训练进食、饮水、挠抓等行为分类器。

## 3. Animal Kingdom（后续候选）

- 官方项目：[SUTD CV Animal Kingdom](https://sutdcv.github.io/Animal-Kingdom/)
- 官方代码与下载说明：[GitHub](https://github.com/SUTDCV/Animal-Kingdom)
- 论文：CVPR 2022，面向多物种动作理解，包含动作识别、姿态估计等任务。
- 优点：动作标签更丰富，可寻找 eating、drinking、walking/running、resting、grooming/scratching 的近似类。
- 限制：物种和场景非常杂，家庭猫狗占比并不保证；标签需要重新映射并人工复核；全量体量和准备成本高。本周只应先检查标签表与下载条款，不直接当成项目准确率测试集。

## 4. MammalNet（研究参考，不适合本周落地）

- 官方论文：[CVPR 2023 论文](https://openaccess.thecvf.com/content/CVPR2023/html/Chen_MammalNet_A_Large-Scale_Video_Benchmark_for_Mammal_Recognition_and_Behavior_CVPR_2023_paper.html)
- 论文报告 18,346 段视频、约 539 小时、12 种高层行为，覆盖约 800 个哺乳动物物种和 173 个类别。
- 优点：适合研究跨物种行为表征和迁移学习。
- 限制：主要面向广泛哺乳动物与生态研究，体量过大，与室内猫狗固定机位域差明显；本周下载和训练收益低。可在后续做预训练/标签体系参考。

## 5. EgoPet（不采用）

- 论文：[EgoPet: Egomotion and Interaction Data from an Animal's Perspective](https://arxiv.org/abs/2404.09991)
- 数据来自宠物第一视角，研究自运动与互动。
- 本项目输入是房间固定摄像头、手机/大疆 UVC 或监控 RTSP，视角差异太大，因此不用于当前训练或准确率对比。

## 本周可执行的数据路线

1. 下载 PRS 的 `dog_behavior_clips.csv`，按 `source_video_id` 去重分组。
2. 抽取 24 个短视频作为固定回归集，不进入 Git，只保存清单、哈希和来源。
3. 每段取中间帧、1/3 帧、2/3 帧各一张，分别跑当前单帧视觉识别；视频标签只作为粗参考，人工再确认真实可见行为。
4. 输出混淆记录：真值、模型输出、置信度、是否需纠正、失败原因（遮挡、夜视、距离远、只靠单帧无法判断等）。
5. 用普通摄像头自采每类 3～5 段，重点补饮水/进食分离和 scratching。涉及宠物主人或室内画面时先取得授权，原视频不上传仓库。
6. 当前阶段只报告“小样本回归集准确率 / 纠正率”，不称为通用识别准确率。

## 最关键的技术判断

- `low_activity` 是“连续观察窗内位移相对个人基线下降”，无法由一张图或一个短视频可靠标注；训练短片分类器时应改成 `resting/lying`，最终由时间窗聚合规则再得到 `low_activity`。
- `scratching` 是重复动作，单帧视觉模型难以区分挠抓、舔毛和单次触碰，最终需要 3～10 秒短视频或连续多帧特征。
- `eating` 与 `drinking` 都依赖口鼻靠近容器并持续动作，仅靠一个中间帧容易互相混淆；评测中必须单独统计该纠正方向。
- 因此，公开数据本周最适合用于**测当前系统哪里会错**，而不是仓促训练并宣称高准确率。

## 决策记录（2026-12-10）：暂不扩数据集，先解决主体像素

把 PRS Group 28 全量取回（196 段 / 243 MB / 65 只犬）并跑完六组实验后，结论是
**继续买数据、换更大数据集是错的投入方向**。三条理由都有实测支撑，见
`behavior-baseline-2026-12-10.md`：

1. **瓶颈不在数据量，在主体像素。** 准确率从 0.489（RandomResizedCrop 扩 4 类）
   走到 0.556 再走到 0.656，最大的一次涨幅来自关掉类别加权，而不是换数据集。
   而换成 MobileNetV3-Large + 320 输入反而掉到 0.356（过拟合）：参数一多，
   109 个训练片段不够用。也就是说现在加"更多同质量数据"边际收益有限，
   真正限制上限的是画面里那只动物只占很小一块。
2. **域不匹配是结构性的。** 数据全是室内**犬**，产品里是**猫**，机位、光照、
   距离都不同。再换一个公开集，仍是别人家的狗、别人家的机位，只是把
   域偏移换个样子，不能变成产品可用能力。
3. **模型还没接进产品链路。** 现在 `/ai/recognize` 在无可用模型时诚实返回
   `4101`，识别链路本身是通的但未启用。先扩数据集等于给一条没通电的线加铜。

**因此改做的是**：在分类器前面先加主体定位（检测/裁剪），把画面裁到动物身上
再分类。这一步不需要新数据集就能验证——用现有 196 段，对比"整图"与
"先裁再判"的片段级准确率，就能量化主体像素到底值多少。若裁剪后指标明显上升，
再谈数据；若裁剪后仍上不去，才说明是数据问题，届时再按
`behavior-data-collection.md` 自采猫的家庭摄像头样本（自采 1 段胜过公开集 10 段，
因为域是对的）。

**重开数据投入的三个前提**（同时满足才做）：① 已有可用的主体检测/裁剪；
② 自采的猫样本能覆盖 `eating`/`drinking` 分离与 `scratching`（公开集永远给不了）；
③ 每类片段数越过 40 段门槛（当前 active 28 / eating_drinking 23，本来就没过）。

## 来源核验

- PRS Group 28 数据卡及 README（Hugging Face，访问于 2026-12-08）。
- Oxford Visual Geometry Group，Oxford-IIIT Pet 官方数据页（访问于 2026-12-08）。
- SUTD CV，Animal Kingdom 官方项目、仓库与 CVPR 2022 论文。
- Chen 等，MammalNet，CVPR 2023 官方论文。
- Bar 等，EgoPet，arXiv:2404.09991。
