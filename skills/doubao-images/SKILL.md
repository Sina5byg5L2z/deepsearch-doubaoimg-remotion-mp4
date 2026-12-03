---
name: doubao-images
description: 视频图片供给路由总入口（原豆包插画 skill 扩容）：四种方法地位完全等价——A 豆包生图 / B 代码绘图（流程图·信息图·代码渲染） / C 网页搜图（真实素材） / D 不配图——无默认产线，先 Step 0 实况判定再选方法。红线：「生图」≠「豆包生图」，词面触发词（生图/补图/做图/配图）禁止直连方法 A。触发词：生成插画、批量生图、豆包画图、视频配图、流程图、信息图、搜图、封面图。
license: MIT
metadata:
  version: "3.0"
  stage: "3-images"
---

# 阶段 3 · 视频图片供给（按需路由，不死板套壳）

> 输入：阶段 2 的分镜表（含每场景画面需求）｜ 产出：`img/<场景ID>_<n>.<ext>`（统一回填 Remotion 工程）｜ 依赖：方法 A 需本机 Chrome + `playwright-core`；方法 B 需 Edge/Chrome；看护用独立 skill [`bg-task-sop`](../bg-task-sop/SKILL.md) 的 `watch-bg.mjs`。

## 路由纪律（防偷懒，BLOCKING）

1. **四种方法地位完全等价，无默认产线。** 本 skill 名字里的「doubao」只是历史沿革（前身是豆包插画脚本），**不代表方法 A 优先**。
2. **词面触发词禁止直连方法 A**：「生图」「补图」「做图」「配图」等词出现时，只说明任务属于本 skill 管辖，不说明该用哪个方法——必须先走 Step 0 实况判定。
3. **「生图」≠「豆包生图」**：生图是任务类别，四个方法都是它的解，等价竞争，由判定结果决定胜负。
4. **判定结果的映射是唯一的**：只有「插画感 + 画面无文字」才允许选 A；判不出来 A 就落到 B/C/D，禁止为了用 A 而放宽判定。
5. **实测教训（2026-11-04）**：「code-animation-prompts 补静帧」任务被误路由到方法 A——该项目本质是代码生成风格库，正确解是方法 B 的代码实现渲染（写 Canvas 实现取帧），方法 A/B/C 全部是错误答案。教训：**任务对象的本质决定方法，不是词面**。

**v3.0 核心变化：视频里的图 ≠ 插画。** 它可能是插画、封面、章节卡、流程图、信息图、对比图、真实照片、界面截图，也可能根本不需要图。本 skill 不再假定「所有场景都走豆包生图」，而是逐张判定后路由到最合适的方法。一批发里可以混用方法。

## Step 0 · 实况判定（BLOCKING，先看再路由）

对分镜表**逐场景**判定三件事，禁止整批一刀切：

1. **用途**：这张图在视频里干什么？插画氛围 / 封面 / 章节卡 / 讲流程 / 讲数据 / 展示真实事物 / 什么都不需要。
2. **是否含必须精准的文字或数据**：流程图、信息图、带标注的示意图——AI 生图文字必乱码，一律走方法 B。
3. **是否要求真实感**：真实照片、人物、实物、软件界面截图——AI 生图会露馅，走方法 C。

判定结果写回分镜表（每场景标注 `A/B/C/D` + 一句话理由），然后分方法批量执行。

## 路由表

| 判定 | 方法 | 典型画面 |
|---|---|---|
| 插画感场景、画面无文字 | **A · 豆包生图**（CDP 批量） | 场景描绘、角色、氛围图、封面底图 |
| 流程/结构/数据/需精准文字 | **B · 代码绘图**（SVG/HTML → PNG） | 流程图、信息图、时间线、对比图、带标注示意 |
| 真实照片/实物/界面截图 | **C · 网页搜图**（搜索 + 下载） | 新闻现场、产品实物、软件截图 |
| 文字/动画/代码画面已足够 | **D · 不配图** | 纯排版、Remotion 动画本身即画面 |

---

## 方法 A · 豆包批量生图（CDP 自动化，原流程保留，一天50张）

豆包网页版生图质量足够；通过 Chrome DevTools Protocol 全自动化后可无人值守批量出图。**只用于「插画感 + 无文字」的画面。**

### 前置条件（BLOCKING）

- 场景清单已由阶段 2 产出，且判定为方法 A 的条目**逐条通过「画面无文字」检查**——提示词带文字 = 整批图报废重跑。
- 一次性准备已完成，`launch-doubao.mjs` 能输出 `CDP_READY`。
- 风格固定前缀已与 Step 0 定稿风格一致；先跑 1 条人工目检风格统一，再跑全量。

### 一次性准备

1. `npm i playwright-core`（本机已装 Chrome 即可，无需下载浏览器内核）
2. 用持久 profile 启动 Chrome 并登录豆包（登录态永久保存在 profile 里）：

```bash
chrome.exe --remote-debugging-port=9222 --user-data-dir=./.chrome-doubao \
  --no-first-run --no-default-browser-check https://www.doubao.com/chat/
# 首次手动扫码登录一次，之后不再需要
```

### 批量流程（见 scripts/）

1. **launch-doubao.mjs**：拉起/连接 Chrome，等 CDP 就绪，输出 `CDP_READY`。
   ⚠️ 2026-10-16 实测：沙箱后台任务里 node 的 detached spawn 会 FAIL_LAUNCH、且前台任务结束时
   Chrome 被回收。可靠做法 = **Chrome 与批量脚本放进同一个后台任务**，用 bash 子壳拉起：
   `("/c/Program Files/Google/Chrome/Application/chrome.exe" --remote-debugging-port=9222
   --user-data-dir=<profile> --no-first-run ... &)` && sleep 12 && bash run-illus.sh
2. **run-illus.sh**：**逐行**读 `prompts.txt`（格式 `场景ID|完整提示词`——**每行自带风格前缀与
   「无文字」后缀，脚本不再二次拼接**，2026-10-16 起修），已生成的跳过（断点续跑），
   失败或 0 下载自动重试一次，成功后自动裁底部水印；**结尾按硬规则输出独特标记**：
   全部成功 `BG_SUCCESS doubao-illus`，有失败 `BG_FAIL doubao-illus failed=<场景ID列表>`。
3. **doubao-one.mjs**：单条全流程——发送提示词 → 每 5s 轮询「停止生成」字样消失
   → 确认有新图出现 → 用 playwright 的 `ctx.request.get()`（共享 cookie）下载原图 → 退出。
4. **看护（硬规则 2026-10-10）**：整批任务日志必须以 BG_SUCCESS/BG_FAIL 收尾，
   用 [`../bg-task-sop/scripts/watch-bg.mjs`](../bg-task-sop/scripts/watch-bg.mjs) 做前台/后台看护（标记定论 + 卡死检测），
   禁止向对话输出过程信息、禁止 sleep 或手动轮询。

### 方法 A 关键坑（实测，仅适用于 AI 生图）

- **常驻进程必须活过工具调用**：把「detached 拉起 Chrome + 批量使用」放进**同一个**后台任务里串行执行。
- **下载必须用 `ctx.request.get()`** 共享浏览器 cookie，直接 `<img>.src` 拿到的可能是缩略图。
- 轮询判据**三条件**：页面文字「停止生成」消失 + 有新图 URL + 新图集连续 3 轮（约 15s）无变化。
  发送前 `before` 快照**双拍取并集**（间隔 4s），否则上一轮晚到的图会被算进本轮（串图根因）。
- 每条提示词生成 8 宫格大图，**底部有豆包水印**：用 ffmpeg 裁掉（1536×1024 → `crop=1536:944:0:0`）。
- **「画面无文字」纪律只约束 AI 生图**——这是 AI 生图的坑；方法 B 恰恰以文字精准为优势。
- **每张约 60 秒**：轮询前 60s 内 `fresh=0` 是正常现象，不要提前判死（2026-10-16 误杀过一批好任务）。
- **下载 abort 必重试**：doubao-one 已内置 3 次重试 + `<50KB` 拒收 + 0 下载 exit 3，runner 据此重试。
- 首图出来后人工目检一次风格是否统一，不统一先调固定前缀再跑全量。

---

## 方法 B · 代码绘图（流程图 / 信息图 / 带字图）

**适用**：流程图、信息图、时间线、架构图、数据对比、带精确标注的示意图。

**风格基准样板**：[`assets/sample-handdrawn.png`](assets/sample-handdrawn.png)（源码同目录 `sample-handdrawn.html`，可直接改文字重渲）——手绘风信息图：暖米色底 + 马克笔色块卡片 + 编号彩色徽章 + 粗描边流程箭头 + 底部虚线摘要区（流程说明/关键点/数据流）+ 吉祥物/对话气泡。用它向用户确认风格，或作为新图的起步模板。

**做法**：SVG/HTML 绘制 → 无头浏览器截图导出 PNG：

```bash
"/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" --headless --disable-gpu \
  --hide-scrollbars --force-device-scale-factor=2 --window-size=1400,1080 \
  --screenshot="out.png" "file:///<abs-path>/diagram.html"
```

**风格库扩展（[`code-animation-prompts`](../code-animation-prompts/SKILL.md) skill，2026-11-04 接入）**：方法 B 不必从零写样式——

- 341 种代码动画风格提示词 + 196 张参考静帧，检索：`python "<skill根>/scripts/styles.py" search <关键词>`（如 `水墨`、`粒子`、`时间线`），`show <编号>` 看全文。
- **A–G 系列（代码样片）自带可运行 Canvas 绘制函数** `S.C1(c, w, h, t, s)`（时间参数化 + 固定种子，确定性渲染），可直接抄进 HTML 当画面主体，比手搓样式快且效果稳。
- **需要"会动的信息图/流程演示"**（动态版方法 B）：HTML 提供 `window.renderAt(t)` 时间接口（画面完全由秒数 t 决定、关掉实时循环、随机数固定种子），用随附 `scripts/render_video.py` 逐帧导出 PNG/MP4；静态帧 = 导出单帧 PNG，动态镜头 = 整段 MP4 可直接进合成。依赖：playwright + chromium + ffmpeg 在 PATH。

**要点**：

- 文字 100% 精准可改，改稿只改 HTML 重渲，成本≈0；数据型图表可与真实数据联动生成。
- 手绘感字体用系统楷体 `"KaiTi","楷体"`；风格应**跟随项目定稿风格**（如复古电视风就配像素字体 + CRT 色板），不默认套手绘风。
- 批量 = 一个模板脚本 + 多组数据（场景 ID → 变量注入），同样按硬规则 BG_SUCCESS/BG_FAIL 收尾。
- 产图后必须 Read 目检：文字溢出、遮挡、越界是高频问题，逐张过。

---

## 方法 C · 网页搜图（真实素材）

**适用**：真实照片、人物、实物、新闻现场、软件界面截图——一切「AI 一画就假」的素材。

**做法**：

1. WebSearch / WebFetch 定位候选图源（优先官方站、维基、可转载来源）。
2. 直接下载原图（`curl -L`，核对 `content_type` 与分辨率，`<50KB` 拒收防缩略图）。
3. Read 目检内容相关性；来源 URL 记入 `assets/credits.md`，成片按需注明来源。
4. 界面截图类素材可用无头浏览器自己截（同方法 B 的截图命令），比找图更可控。

**要点**：版权红线——不明确可转载的不进成片；下载素材统一放 `img/` 并保留原始扩展名。

---

## 方法 D · 不配图

文字排版、Remotion 动画、代码画面本身足够时，**明确判定不配图**并写回分镜表。不要为凑数硬生图——低相关度的图会稀释画面信息。

---

## 统一约定（跨方法）

- 产出目录与命名：`img/<场景ID>_<n>.<ext>`，直接对接 [`remotion-film`](../remotion-film/SKILL.md) 工程 `public/img/`。
- **横竖版混排 + 高度约束**（AI 生图随机出 3:4 或 3:2，2026-10-16 实测）：装裱组件**禁止固定 width 拉伸 Img**——
  ```jsx
  // 外层 width: 'fit-content'，Img 双向约束，w 只作 maxWidth、maxH 控制视觉高度
  <div style={{ position: 'absolute', left: x, top: y }}>
    <div style={{ width: 'fit-content', border: '2px solid #3a352b', padding: 18 }}>
      <Img src={staticFile(`img/${src}`)} style={{
        display: 'block', maxHeight: maxH,   // 场景按可用竖向空间给值（y=280 时 ~560，
        maxWidth: w, width: 'auto', height: 'auto'  //  底部小图 330），横竖版都不溢出
      }} />
    </div>
  </div>
  ```
- **凡批量任务**：后台跑 + 日志 BG_SUCCESS/BG_FAIL 收尾 + `watch-bg.mjs` 看护。
- **回填前逐张目检**：风格统一、内容相关、无水印无乱码，才进合成。

## 本 skill 资源

| 路径 | 用途 |
|---|---|
| [`scripts/launch-doubao.mjs`](scripts/launch-doubao.mjs) | 方法 A：拉起/连接 Chrome CDP（detached），就绪后输出 `CDP_READY` |
| [`scripts/doubao-one.mjs`](scripts/doubao-one.mjs) | 方法 A：单条提示词全流程：发送 → 轮询判据 → 下载原图 |
| [`scripts/run-illus.sh`](scripts/run-illus.sh) | 方法 A：整批跑 `prompts.txt`：断点续跑 + 失败重试 + `BG_SUCCESS`/`BG_FAIL` 收尾 |
| [`scripts/prompts.example.txt`](scripts/prompts.example.txt) | 方法 A：`prompts.txt` 格式示例（`场景ID\|提示词`） |
| [`assets/sample-handdrawn.png`](assets/sample-handdrawn.png) / `.html` | 方法 B：手绘风信息图风格样板（成品图 + 可改源码） |
| 方法 B/C | 无固化脚本：B 按「代码绘图」节现写现渲（模板随项目风格定，可从 assets 样板起步），C 按「网页搜图」节现搜现下 |
