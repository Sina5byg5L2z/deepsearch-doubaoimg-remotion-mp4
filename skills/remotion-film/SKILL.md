---
name: remotion-film
description: Remotion 代码合成视频工程指南：工程结构、timeline 构建器、TTS 时长对齐与声画同步、两份按气质查询的风格落地手册（含开源项目映射）、剪辑手法强化指南（反 AI 味纪律）。风格选型统一走 code-animation-prompts 的 341 风格库。当用户要用代码/React 合成视频、搭建 Remotion 工程时使用。触发词：Remotion、代码画视频、合成视频、视频工程。
license: MIT
metadata:
  version: "2.2"
  stage: "4-film"
---

# 阶段 4 · Remotion 合成工程

> 输入：`illus/`（裁完水印的插画）、`public/subs/*.json`（逐句字幕）、`durations.json`（TTS 实测时长）｜ 产出：Remotion 工程 + `public/data/timeline.json` + 冒烟渲染片 ｜ 依赖：[`video-script`](../video-script/SKILL.md) 的 `align-subs.mjs`（字幕句级对齐）；渲染与交付走 [`remotion-render-delivery`](../remotion-render-delivery/SKILL.md)。

## 工程结构

```
film/
├── remotion.config.js        # 必须放 workspace 根（setChromiumOpenGlRenderer 等）
├── package.json              # remotion @remotion/cli @remotion/transitions react
├── public/
│   ├── illus/                # 豆包插画（裁完水印）
│   ├── subs/s01.json…        # 逐句字幕 [{t, text}]
│   ├── fonts/                # 从 google/fonts GitHub 下载，FontFace + delayRender 加载
│   └── data/timeline.json    # 全片时间轴（构建器产出）
├── src/
│   ├── index.js              # registerRoot + Composition 注册（Film / Cover 两个）
│   ├── kit.jsx               # 皮肤层：字体、色板、字幕条、章节进度、质感层（噪点/扫描线/暗角）
│   ├── Film.jsx              # 场景组件：读 timeline，逐段 <Sequence>
│   └── Cover.jsx             # 封面组件（remotion still 单独渲）
└── build-timeline.mjs        # 通用模板见 scripts/build-timeline.mjs
```

## timeline.json 构建器（核心中间层）

- 输入：`durations.json`（TTS 实测时长）+ 每段字幕 JSON
  （字幕 t 推荐先用 [`video-script`](../video-script/SKILL.md) 的 `align-subs.mjs` 按音频实测对齐，
  估算 t 也能跑，但句级字幕会有早出/晚出偏差）
- 输出：`{ fps, durationInFrames, segments: [{id, fromF, durF, from, dur, audioOffsetMs, chapter}], subtitles: [{from, to, lines}], chapters, total, audio: {voiceEndSec, padToSec} }`
- **一切时间量化到整数帧**：片头留白、段间呼吸（0.55s）、每段 from/dur 在输出前全部经过
  `Math.round(sec * FPS)` 落到帧网格（FPS 环境变量可配，默认 30，必须与 Composition 一致）
- **段落时长 = TTS 实测时长**（帧量化后）+ 段间呼吸，总时长据此推算
- 中文字幕自动换行：标点优先断行、数字/小数点/省略号不拆开（完整实现见 [`scripts/build-timeline.mjs`](scripts/build-timeline.mjs)）

## 声画同步硬规则（违者必出不同步）

1. **单一时间源**：视频 Sequence 和音频 adelay 都消费 timeline.json，
   **禁止用 durations.json 重新累加偏移**——漏掉片头留白 0.4s = 全片恒定偏移；
   段间呼吸取值与 timeline 不一致 = 逐段累计漂移（越到后面偏得越多）。
2. **视频侧用整数帧**：`<Sequence from={s.fromF} durationInFrames={s.durF}>`，
   Composition `durationInFrames={tl.durationInFrames}`；不要从秒值再乘 fps（浮点往返有误差）。
3. **音频侧用 audioOffsetMs**：混音偏移直接读 `segments[].audioOffsetMs`（已做整数帧→毫秒换算），
   混音脚本见 [`remotion-render-delivery`](../remotion-render-delivery/SKILL.md) 的 `build-audio-mix.mjs`。
4. **音频必须比视频长**：timeline 的 `audio.padToSec` = 视频总长 + 1s，
   混音补静音到该长度后再与 `--muted` 视频封装——否则 `-shortest` 会把视频结尾裁掉。
5. **交付前核对三长**：`ffprobe` 成片总时长 ≈ timeline.total（±0.2s）；
   混音时长 == padToSec；语音结束点（voiceEndSec）处人声已收尾。

## 渲染入口与基本参数

```bash
node node_modules/@remotion/cli/remotion-cli.js render src/index.js Film out/full.mp4 \
  --x264-preset=faster --muted
# .bin/remotion 是 sh 包装脚本，用 node 直接跑 cli 入口
# 并发数不传（走 Remotion 默认）：实测 --concurrency=10 反而比默认慢
# --muted 渲染无声视频，音轨由 ffmpeg 后期混入（见 remotion-render-delivery）
```

## GPU 硬件加速（写 remotion.config.js 前必查）

**配 config 前必须现场跑 `nvidia-smi` 查卡——不许假设这台机器没卡。**
有卡就把硬件加速写进 config，渲染中途换参数 = 进度全废。

```js
// remotion.config.js —— 参数一律传字符串；不要 import 枚举（4.0.x 里不存在那个枚举）
Config.setChromiumOpenGlRenderer('angle-egl');    // Chromium 走 GPU 合成
Config.setHardwareAcceleration('if-possible');    // 硬件编码，不支持时自动回落
```

- **硬编开启后禁传 `--x264-preset`**——它只作用于 libx264 软编，硬编下传了无效还混淆调参。
- 实测数据（2026-10-11，RTX 3050 Laptop）：同一工程全片渲染，无 GPU 2 小时 → 开硬件加速 15 分钟。
- `nvidia-smi` 不存在的机器才跳过本节走纯 CPU（提速参数见 [`remotion-render-delivery`](../remotion-render-delivery/SKILL.md)）。

## 剪辑手法纪律（必读）

**动手写任何场景组件前，先读 [`references/editing-craft.md`](references/editing-craft.md)。**
它是「成片简陋」的对症药：节奏密度、3 层视差、摄影机感、in/out+stagger 纪律、
禁 linear、转场轮换、逐字文字动效、声画同步、噪点暗角质感层、渲染前自检清单。
每条都对应 Remotion 具体 API（spring / interpolate / Sequence / TransitionSeries）。

## 风格选择

**风格来源 = [`code-animation-prompts`](../code-animation-prompts/SKILL.md) 的 341 风格库**（2026-11-04 起
取代原 12 风格样板页 `assets/style-samples.html`，该文件已删除）。用户已在 research-to-video Step 0
定稿「风格编号 + 名称 + 主题适配说明」，照此执行，不要再让用户重选。

**两份落地手册按气质查询**（只管 Remotion 怎么实现，不管选什么风格）——341 库里选中的风格
若与下列气质相近，就查对应手册拿实现要点（色板构造/字体/动效 API/质感叠加）：

- [`references/style-7-methods.md`](references/style-7-methods.md)：像素 / 复古电视 / 手绘绘本 / 3D /
  产品宣传片 / 印刷排版（知识科普）/ 自由发挥
- [`references/style-open-source.md`](references/style-open-source.md)：Neo-Brutalism ← neobrutalism.dev /
  Geist 暗色极简 ← vercel/geist / Aceternity 发光渐变 ← Aceternity UI /
  Rough.js 草图黑板 ← roughjs / 数据大屏 ← ECharts 生态（含混搭规则）

风格要点：

- **一种风格贯彻全片**，配色 ≤ 4 主色 + 1 强调色，字体 1 标题 + 1 正文
- **质感用叠加层**：画完内容层，上面套扫描线/纸纹/暗角层，两层解耦
- **手机优先**：主体大、字大、元素少，所有自检包含"缩到手机大小还认得出吗"
- 配乐/动效同源：动效切点落在 BPM 网格上

**现成绘制函数库（[`code-animation-prompts`](../code-animation-prompts/SKILL.md) skill，2026-11-04 接入）**：
单个特效镜头（水墨晕开、字雨、粒子、大字冲击等）不必手写——A–G 系列自带 Canvas 绘制函数
`S.X(c, w, h, t, s)`（t 秒、s 为状态对象、固定种子确定性渲染），包一层 Remotion 组件即可嵌入：

```jsx
const t = useCurrentFrame() / fps;
useEffect(() => { drawFn(canvasRef.current.getContext('2d'), width, height, t, stateRef.current); }, [t]);
```

先用 `python "<skill根>/scripts/styles.py" search <关键词>` 选风格，整段动画镜头也可走其 `renderAt(t)` 接口 + `render_video.py` 先导出 MP4 再当素材混入。

## 外部字体加载（日文/中文字体）

从 google/fonts GitHub 下载 ttf 到 `public/fonts/`，组件里用 `FontFace + delayRender/continueRender`
阻塞加载，**catch 分支里也必须 continueRender**（否则渲染卡死）。

## Prompt 模板库（在线）

Remotion 官方维护的社区提示词画廊：**https://remotion.dev/prompts**（点赞排序、一键复制，
含地图动画/新闻高亮/产品 Demo/数据图表/歌词视频等 21+ 条实战提示词）。
做特定类型视频前先找同类模板改内容。GitHub 整理镜像：
https://github.com/Quriosity-agent/remotion-prompts（含中文分类版）。

## 冒烟测试

写完工程先渲 `--frames=0-90` 出完整 mp4（含封装步），浏览器预览不报错不算数。
冒烟通过才允许跑全片。渲染与失败恢复的全部硬规则见 [`remotion-render-delivery`](../remotion-render-delivery/SKILL.md)。

## 本 skill 资源

| 路径 | 用途 |
|---|---|
| [`scripts/build-timeline.mjs`](scripts/build-timeline.mjs) | timeline.json 通用构建器：帧量化 + 字幕自动换行 + 章节进度 |
| [`references/editing-craft.md`](references/editing-craft.md) | 剪辑手法纪律 12 节 + 渲染前自检清单（写场景组件前必读） |
| [`references/style-7-methods.md`](references/style-7-methods.md) | 落地手册 A（像素/复古电视/手绘绘本/3D/产品宣传/印刷排版） |
| [`references/style-open-source.md`](references/style-open-source.md) | 落地手册 B（Neo-Brutalism/Geist 暗色/发光渐变/Rough.js 黑板/数据大屏）+ 混搭规则 |
