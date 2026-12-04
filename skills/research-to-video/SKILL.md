---
name: research-to-video
description: 全自动视频流水线总入口：深度调研 → 文案分镜 → 图片供给（豆包生图/代码绘图/搜图按需路由） → Remotion 合成 → 渲染 QA 发布。当用户给出一个选题要做视频（B站/科普/专题）时使用，按阶段编排 video-research、video-script、doubao-images、remotion-film、remotion-render-delivery 五个子 skill。触发词：做视频、选题成片、全自动视频流水线。
license: MIT
metadata:
  version: "2.3"
  stage: "orchestrator"
---

# 调研到成片 · 全流程编排

> 输入：一个选题 + 用户边界 ｜ 产出：可发布的 `成片.mp4` + `cover.png` + `发布信息包.md` ｜ 依赖：本 pack 全部 5 个子 skill（video-research / video-script / doubao-images / remotion-film / remotion-render-delivery，见下表）。

给一个选题，产出一条有事实依据、有插画、有旁白字幕、可直接发布的 MP4 成片。

本 skill 是编排层，只做阶段调度与验收；具体执行规则在各子 skill 里：

| 阶段 | Skill | 交付物 | 通过标准 |
|---|---|---|---|
| 1. 调研 | [`video-research`](../video-research/SKILL.md) | FINAL_调研报告.md + 事实卡片 | **初次交付即满维度（十维度清单自查通过）**；独立 Agent 校验通过且校验员指出的遗漏已当场闭合；专名全部逐字核实 |
| 2. 文案 | [`video-script`](../video-script/SKILL.md) | 视频文案.md（含逻辑大纲）+ 分镜表 + 字幕稿 + prompts.txt | 一句话主线 + 幕级论证链已定稿且连读通顺；钩子选型完成；八项自检全过；字幕逐句编号 |
| 3. 图片供给 | [`doubao-images`](../doubao-images/SKILL.md) | img/*.{jpg,png}（逐场景路由：A 豆包生图 / B 代码绘图 / C 搜图 / D 不配） | Step 0 实况判定写回分镜表；每张目检通过后才回填工程 |
| 4. 合成 | [`remotion-film`](../remotion-film/SKILL.md) | Remotion 工程 + timeline.json | 冒烟渲染（0-90 帧）通过 |
| 5. 渲染 | [`remotion-render-delivery`](../remotion-render-delivery/SKILL.md) | 成片.mp4 + cover.png + 发布包 | 抽帧 QA 通过；ffprobe 时长核对 |

## Step 0 · 风格确认（BLOCKING，最先执行）

**风格唯一来源 = [`code-animation-prompts`](../code-animation-prompts/SKILL.md) 的 341 风格库**（2026-11-04 起，
原 12 风格样板页已退役，其两份方法论降级为 remotion-film 的落地手册，只管实现不管选型）。
开工前做两选一：

- **手动挑选**：把 [`code-animation-prompts/assets/library/风格挑选.html`](../code-animation-prompts/assets/library/风格挑选.html)
  present 给用户（离线可搜/勾选/导出清单），用户从 341 种里挑 1 个主风格（可加 1 个副风格点缀）。
- **AI 自动匹配（默认推荐）**：用户说「自动」→ 在**阶段 1 调研结束时**按下面的气质矩阵取检索词，
  用 `python "<skill根>/scripts/styles.py" search <词>` 从 341 目录找 2–3 候选，选定主风格 + 一句话理由，
  直接进入阶段 2；用户可否决一次（说「换一个」则取第二候选）。

| 题材 | styles.py 检索词 |
|---|---|
| 历史回顾 / 年代叙事 / 怀旧 | 复古、电视、胶片、CRT |
| 游戏机制 / 复古科技 / 电子乐 | 像素、街机、荧光 |
| 人物故事 / 温暖叙事 / 大众科普 | 手绘、绘本、卡通、温暖 |
| 空间结构 / 机械原理 / 产品拆解 | 3D、立体、空间 |
| 工具教程 / 效率演示 / 软件评测 | 极简、科技、UI |
| 年鉴式数据梳理 / 调研报告可视化 | 印刷、排版、杂志、图表 |
| 强观点输出 / 快节奏混剪 / 开场炸场 | 冲击、大字、故障 |
| 开发者话题 / AI / 科技深度 | 暗色、代码、终端 |
| 高端产品叙事 / 未来感 | 渐变、发光、玻璃 |
| 课堂讲解 / 轻松吐槽 / 草稿标注 | 草图、黑板、手写 |
| 数据盘点 / 榜单 / 年度总结 | 大屏、数据、图表 |

- **禁止先开工、中途再问风格**——风格返工 = 全片重渲（实测教训）。
- 确认后把「风格编号 + 名称 + 主题适配说明」写进工程约定再动工；混合题材允许主风格 + 副风格点缀
  （如主叙事复古电视 + 数据幕印刷排版）。
- 用户中途离开也没关系：挑选器在手，下一轮回来直接指编号或说「自动」即可。

## 规则分级约定（全套 skill 统一）

- **[必须]**：硬门槛，跳过即报废/白跑/事实事故。只保留三类——防返工、防白跑、防事实事故。
- **[建议]**：技艺类增强，违反只是质量下降，按题材裁剪。
- **流程裁剪**：整条流水线可按规模裁剪——单事实快查类任务可合并阶段 1+2、跳过 Issue Tree
  与成稿技艺；完整专题（5 分钟以上成片）走全流程，[必须] 项不可裁。

## 编排纪律

1. **[必须] 不许跳阶段**：Step 0 风格没确认就不调研产出文案；调研没过校验就不写文案；图片没齐（含判定为 D 的场景已标注）就不启动合成。
2. **[必须] 每阶段结束向用户展示中间产物**（风格样板确认、调研结论、文案、图片产出九宫格、冒烟渲染片），确认后进入下一阶段。
3. **[必须] 上下文纪律——重活全部下沉子 Agent**：主线程只做决策与验收，批量搜索、专名回查、社区挖掘、
   批量生图、长渲染一律派子 Agent 或后台任务承接。子 Agent 提示词必须**自包含**
   （目标/边界/输出格式/读写文件路径），产物经工作区文件传递，只返回「≤200 字摘要 + 产出文件路径」。
4. **[必须] 后台任务标准流程**：一切后台任务（生图/TTS/渲染）按 remotion-render-delivery 的四步 SOP 走
   （提交带收尾标记 → 健康门 → 阻塞等待定论 → 渲染类同时开监控网页），不依赖推送通知，严禁 sleep 轮询。
5. **[必须] 文案工艺门槛**：阶段 2 写文案前先定逻辑大纲（一句话主线 + 幕级论证链，
   连读不通顺不得进入正文写作），再完成钩子选型（环境装有 `short-video-script-cn` skill 时
   先查其爆款结构库；没有则按 video-script 的钩子类型自行选型），写完跑完八项自检并全过。
   向用户展示文案时，逻辑大纲放在最前面给用户先审。
6. **[必须] 产物零过程叙述**：文案、台词、字幕、画面文本只含对观众有用的内容；工作过程叙述与制作标记
   （「我们按这个节奏来」「已优化」「定稿」）禁入任何交付物，验收结论只进汇报（证据留日志与抽帧）。
7. **[必须] 抽帧 QA**：渲完抽 5–9 帧目检，发现问题改完重渲再交付。
8. **[建议] 提速参数、风格混搭、发布时段优化**等按需取用，不作为流程门槛。

## 配音（TTS）路由（[必须]，阶段 4 合成之前完成）

全片配音统一走独立 skill [`hybrid-tts`](../hybrid-tts/SKILL.md) 的 `hybrid_tts.py`
（真身 `~/.agents/skills/hybrid-tts/scripts/`，CosyVoice 仓库 `D:/code/CosyVoice`，模型 `C:/models/Fun-CosyVoice3-0.5B`）：

- **[必须] noun 模式（默认）**：文案里的日语名词（假名串 + terms 读音表术语）单独送 CosyVoice3，
  中文块走 edge-tts 拼接。一般整段话里只有名词是日语，不许把含日语的整句都送 CosyVoice，
  也不许让中文 TTS 直接读假名（实测错读案例：YOASOBI 的 ヨアソビ 被中文 TTS 读成「ヨアソバイ」）。
- **[必须] 读音表先行**：写完文案就登记 `terms.json`——分类标准是词的**语言**不是写法：
  日文名词送 CosyVoice（假名串自动检测；罗马字写法的日语词如 YOASOBI 正读是日文ヨアソビ，
  检测不到必须登记 kana——上期实测中文 TTS 把 YOASOBI 读成ヨアソバイ）；英文名词
  （Bump of Chicken/Tummy/RADWIMPS，实测读音正确）与汉字歌名（有心论/夢番地，默认中文读法）
  不登记不路由；读音拿不准先查证，禁凭印象。
- **[必须] 渲染前核对读音**：`ja_terms_report.json` 的 `sent_reading` 逐条核对，
  `terms_not_found` 非空（拼写错/文案漏改）必须处理后重跑；配音完成 ≠ 读音正确，报告核对通过才算。
- 输出契约 `tts/sXX.wav + durations.json` 不变，`durations.json` 是阶段 4 `build-timeline` 的输入。

## 典型目录约定（工作区）

```
<workspace>/
├── research/          # 阶段1 中间产物
├── 文案/               # 阶段2：视频文案.md、分镜表.md、发布信息包.md
├── prompts.txt        # 场景ID|插画提示词（doubao-images 方法 A 的输入，仅判定为 A 的场景需要）
├── img/               # 阶段3 产出图片（A/B/C 三方法统一目录，替代旧 illus/）
├── audio/             # TTS 逐段 wav + durations.json 时长表
├── film/              # 阶段4 Remotion 工程（public/illus、public/subs、src/）
└── film/out/          # 阶段5 渲染日志、成片、封面、qa 抽帧
```
