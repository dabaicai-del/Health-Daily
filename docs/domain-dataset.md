# 域内评测集：采集、标注、出表

> 目标只有一个：把 `eval-protocol.md` 覆盖表里那五个「未覆盖」变成有数字。
> 跨域数字（PRS）只能说明"换一只宠物掉多少"，回答不了"在我家准不准"。
>
> 配套：`scripts/label_tool.py`（标注工具）、`tools/label/index.html`（页面）、
> `scripts/test_label_tool.py`（24 项单测）、`data/domain/README.md`（目录约定）。

---

## 一、要采多少

对人力做过压缩，比"每类 30 段 × 240 段"轻得多：

| 维度 | 取值 | 说明 |
|---|---|---|
| 光照 | `day`、`dusk`、`night_ir` | 至少 2 种；夜间红外与傍晚低照度的失败模式相近，可以合并成一组 |
| 机位 | `overhead`（俯拍）、`side`（侧拍） | 2 种 |
| 宠物 | ≥2 只 | 猫狗各一只最好。当前公开数据全是犬，这是已知偏差 |
| 每类段数 | 8–10 段 | 八类合计 **70–90 段** |
| 每段时长 | 3–10 秒，标起止 | 与 `behavior-data-collection.md` 的采集单位一致 |

**为什么 8–10 段就够开始**：单类 8 段时，逐类召回的分辨率是 1/8 = 12.5%，只能看出
"这一类整体有没有跑通"；要谈 5 个百分点以内的差别，单类需要 ≥30 段。先采 8–10 段把
链路跑通，再决定往哪一类加人。

## 二、目录与命名

```
data/domain/clips/<group_id>/<片段>.mp4
```

- `group_id` 用**宠物标识**（例如 `cat-tuanzi`）。同一只宠物的所有片段必须同组，
  切分按组隔离，否则同一条狗会同时出现在训练与测试里，指标虚高。
- 片段名任意，但同一个 `group_id` 内不要重名 —— 工具用文件名（去后缀）当 `sample_id`。
- `lighting` / `camera` / `species` 交给命令行默认值（一次采集通常是常量），
  需要逐段不同时再手改导出后的清单。

## 三、八类的操作定义

按 [`behavior-data-collection.md`](behavior-data-collection.md) 第 2 节。最容易混的四组，
标注时必须按它判：

| 易混 | 判据 |
|---|---|
| 饮水 vs 进食 | 口鼻对着水碗且出现吞咽 / 对着食盆出现咀嚼 |
| 舔毛 vs 抓挠 | 抓挠有**重复、短周期**的动作与身体抖动；舔毛是持续舔舐 |
| 路过食盆 vs 进食 | 停留时长：< 3 秒且没有取食动作算路过 |
| 玩耍 vs 警觉 | 有位移与玩具互动算玩耍；静止、竖耳、盯某处算警觉（当前无对应行为码，记 `unknown`） |

`near_hazard` 依赖**机位标定的危险区**，换机位必须重新标定，否则这一类的标签没有意义。
`vomiting` 是短时事件，标起止要精确到出现姿态的那几秒。

## 四、标注

```powershell
python scripts/label_tool.py --clips data/domain/clips --out data/domain `
  --species cat --lighting day --camera overhead --port 8020
```

浏览器打开 <http://127.0.0.1:8020>：

- 左侧片段列表，圆点变绿表示已标；
- 右侧 `<video>` 可拖动（服务端支持 Range，`206 Partial Content`）；
- `1–8` 选行为码，`[` 设起点、`]` 设终点、`空格` 播放暂停、`S` 保存、`J/L` ±0.2 秒；
- 「保存」后自动跳到下一个未标片段；
- 「导出清单」下载 `manifest.csv`。

存储是 `data/domain/labels.jsonl`，append-only：同一片段重复保存以最后一行为准，
坏了一行不影响其它行（不会因为你 Ctrl+C 打断一次就丢掉整份标注）。

**双人复核**：第二位标注者用 `--reviewer anno-2` 起另一个 `--out` 目录独立标，
两人一致才把导出的 `reviewed` 改成 `true`。工具**永远导出 `false`** ——
它不该替人决定复核是否完成。

## 五、清单字段

| 字段 | 含义 |
|---|---|
| `sample_id` | 片段标识（文件名去后缀） |
| `path` | 相对 `--clips` 目录，供抽帧脚本定位视频 |
| `label` | 八类行为码之一 |
| `group_id` | 宠物标识，切分与分组都按它 |
| `species` | `cat` / `dog` |
| `lighting` / `camera` | 光照 / 机位，用于分组指标 |
| `start_sec` / `duration_sec` | 标注的片段区间 |
| `reviewed` | 双人复核完成才 `true` |
| `source_url` / `license` | 自采写 `self-collected`；第三方数据必须写清来源与许可 |

## 六、从标注到出表（四条命令）

```powershell
$ff = "desktop\node_modules\@ffmpeg-installer\win32-x64\ffmpeg.exe"

# 1. 抽帧：输出 <label>/<sample_id>_NN.jpg，八类各一个目录
python scripts/prepare_behavior_frames.py data/domain/manifest.csv data/domain/clips `
  data/domain/processed --frames 8 --workers 4 --ffmpeg $ff

# 2. 出预测：--metadata 让光照/机位进入分组键
python scripts/evaluate_behaviors.py edge `
  --data data/domain/processed `
  --metadata data/domain/manifest.csv --group-columns lighting camera `
  --model models/behavior-prs3-native/model.pt `
  --out runs/behavior/eval/pred-domain.csv

# 3. 出报告：八类逐类 P/R/F1、宏 F1 + 区间、拒识率、阈值扫描、覆盖表
python scripts/evaluate_behaviors.py report `
  --series "域内=runs/behavior/eval/pred-domain.csv" `
  --out-dir runs/behavior/eval/domain

# 4. 训练/评测都用这套口径；域内集与跨域集分开报告，不许合并成一组好看的数字
```

第 3 步的 `report.md` 会替换掉 `eval-protocol.md` 里那张跨域表的位置 —— **两组数字并存**，
域内写在前面，跨域作为泛化能力单列。

## 七、切分纪律

- 训练与评测**按 `group_id` 切**。同一只宠物的片段不能同时出现在两侧。
- 域内集只用于评测时，切分可以不那么严格；但要在报告里写明"评测集与训练集无可比性"。
- 想把域内数据也拿去微调时，**必须先切 split 再抽帧**，不能抽完帧再按图随机切。

## 八、验收清单

1. `labels.jsonl` 里没有 `behavior` 不在八类之内的行；
2. 导出清单的 `path` 全部能在 `clips/` 下找到；
3. 每个 `group_id` 至少 8 段，且八类的段数都进了报告（没有的类如实写"未覆盖"）；
4. 报告里 `reviewed=false` 的比例要写出来 —— 单人标注就是单人标注；
5. 任何人照第六节四条命令能在半小时内复现同一张表。

## 九、已知限制

1. **没有 episode 级起止真值**。工具标的是"这一段属于哪类"，不是"行为从 3.2 秒到 7.8 秒"。
   要算时间 IoU、段级精确率，得再采一批带精确起止的片段（`start_sec`/`duration_sec`
   已经预留，但当前不参与指标）。
2. **`reviewed` 目前只表示"双人走过流程"**，不等于分歧已裁决。
3. **工具不做质量校验**（例如"标成进食但画面里没有食盆"），只能靠复核。
4. **一个片段只标一个行为**。同类多段、或一段里两个行为交叉时，按主导行为标，
   并在备注里写清 —— 这是为了与上游 PRS 的标签粒度可比。
