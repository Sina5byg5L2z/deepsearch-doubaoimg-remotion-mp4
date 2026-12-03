---
name: remotion-render-preflight
description: Remotion 长视频渲染防白跑清单（本机验证）。凡是渲染超过 2 分钟的 Remotion 工程，渲染前必须执行本清单：第一层管线冒烟 + 第二层内容级质量门（检验片全量抽帧、观众视角验收）。质量门全绿才允许启动全片渲染，评判标准 = 过门后一次全量渲染不再有任何问题。渲染失败时按恢复路径回收中间产物，禁止直接重渲。
---

# Remotion 长片渲染防白跑清单

> 背景（2026-10-05）：RADWIMPS MV 全片渲染 20 分钟后挂在最后封装步，系统 %TEMP% 下的
> stitch 临时目录被清，连中间产物一起丢失，只能整个重跑。此前也有多次白跑记录。
> 本清单的每一条都是实测踩坑后的硬规则。

## 渲染前（缺一不可）

1. **CLI 入口**：`node node_modules/@remotion/cli/remotion-cli.js render ...`
   （workspace 根目录执行；`node_modules/remotion/cli.js` 不存在，npx 会丢环境变量）。
2. **temp 指向持久目录 + 空间足够的盘**：命令前缀
   `TEMP="D:\\remotion-tmp" TMP="D:\\remotion-tmp"`，先 `mkdir -p` 并 `df -h` 确认盘有 ≥20G
   （31k 帧 1080p jpeg95 临时帧要 15G+；2026-10-05 实测 C 盘只剩 7.9G → ENOSPC 在 76% 处炸掉白跑）。
   系统 %TEMP% 在本机会被清理，长渲染中途或结尾必炸。
3. **remotion.config.js 必须在 workspace 根**（setBrowserExecutable / setPublicDir 等）。
   **多工程共享这份 config：渲染前必须核对 publicDir 是否被其他工程改走**
   （2026-10-05 实测：ordermade-mv 会话把 publicDir 改成自己的 public → radwimps-film 全图 404 白跑）。
4. **渲染前检查分两层，缺一不可（2026-10-24 定稿；2026-12-04 黑字事故后重构内容级检查）**：
   - **第一层·管线冒烟**：渲 `--frames=0-90` 出一个完整 mp4（含封装/faststart 步），
     不是只看浏览器不报错。这一层只证明"渲染器能跑通"（字体/publicDir/props 等全局错误
     会在头部帧爆出来），**不能证明内容全对**。
   - **第二层·内容级质量门（批量抽帧 + 观众视角验收，2026-12-04 第二次重构）**：内容级问题
     （文字对比度、遮挡压字、溢出截断、转场穿帮、字幕漂移、结尾页）几乎全是时间段绑定的，
     必须**全场景覆盖**。执行路径：
     ① **单浏览器批量抽帧——门禁阶段禁止任何全时间轴渲染（含降耗 draft）**。
     首选：**现成脚本 `scripts/gate-stills.mjs`**——`openBrowser()` 起一次 Chrome，循环
     `renderStill()`（传 `puppeteerInstance` 复用同一浏览器实例），实测每帧 <1s、帧数无上限
     （本机 @remotion/renderer 4.0.534 验证通过）。用法与退出码见脚本头注释。
     降级：`remotion still` 分批跑（每批 ≤12 帧、批内间隔数秒），禁止无间隔连发（压机教训）。
     **"先渲一部降耗检验片再 ffmpeg 抽帧"的方案 = 把门禁建在第二次全渲上，禁止**
     （2026-12-04 实测多烧 29 分钟全渲，用户追责）。ffmpeg 从成片抽帧仅限两种场景：
     渲染后的技术验收、已成片的复检——不作为渲染前门禁的基板。
     帧点 = 每个场景中点 1 帧 + 边界前后各 1 帧 + 片头/结尾，从 timeline.json / 分镜表 /
     LRC 推导，禁止拍脑袋均匀撒点；
     ③ **逐张原尺寸看图**（≥1400px 宽；缩略图只许看构图，禁止作为任何验收依据），
     检查清单四项按序过：**第一项·观众可读性：每一行文字自问"手机上看得清吗"，
     深底上出现黑字/低对比即 FAIL；②遮挡/压字；③溢出/截断；④乱码/破图**。
     关键转场另抽 3–5 帧连续小段看运动错位。
   - **质量门判定（2026-12-04 用户硬规则，最高优先级）**：**全片渲染（成片级）必须在
     质量门通过后才能启动，门的评判标准 = 通过后一次全量渲染不再出现任何问题**。
     检验片发现的问题全部修复后必须重渲检验片复检，全绿才算过门。过门后的全片渲染
     只做技术验收（ffprobe 流/时长/封装）；成片再出内容问题 = 门没做干净，按白跑论处。
     质量验收一律以**观众视角**定义（观众可读性、观感），不以"工程验收"（能跑通/无报错）替代。
   - **返工循环纪律**：in-process `renderStill` 批量验证（单浏览器复用）**不限轮**，
     修一处验一处直到全绿；`remotion still` CLI 仍每批 ≤12 帧、间隔数秒（防压机）。
     禁止用缩略图凑数——帧不够不是压缩画面的理由，批量抽帧路径下帧的成本只是一次浏览器复用。
5. **看门狗自愈（2026-10-08 用户追责后定稿，所有 remotion 调用必须带）**：
   本机 remotion render/still 渲完 node 挂起不退出 → 后台任务永不通知、多步链条卡死在中间步，
   用户被迫手动提示。**渲染命令一律不要裸跑**，用日志看门狗包一层：后台起 node，同时起一个
   轮询进程盯日志里的完成标记（如输出文件名行 / `Encoded N/N`），标记出现后 sleep 8 秒
   `kill -9` 掉 node，`wait` 立即返回、链条自动推进。模板（完整实例见
   `radwimps-film/finish-chain.sh`）：

   ```bash
   rend() {  # rend TAG 完成标记正则 日志文件 命令...
     local tag="$1" marker="$2" logf="$3"; shift 3
     "$@" > "$logf" 2>&1 &
     local np=$!
     ( for i in $(seq 1 720); do grep -qE "$marker" "$logf" 2>/dev/null && break; sleep 5; done; sleep 8; kill -9 $np 2>/dev/null ) &
     local wd=$!
     wait $np
     if grep -qE "$marker" "$logf" 2>/dev/null; then echo "${tag}_EXIT=0"; else echo "${tag}_EXIT=FAIL"; fi
     kill $wd 2>/dev/null
   }
   ```

   注意：kill 后 `wait` 返回 137 属正常；成功与否以日志标记为准。**完成标记 = 最终输出行
   （带文件名+大小的那行），但 ANSI 颜色码会打断 token**：2026-10-10 yonezu-film 实测
   `+ ... yonezu_final.mp4^[[39m ^[[90m196.6 MB^[[39m`——文件名和大小之间夹颜色码，
   「文件名 空格 大小」紧邻匹配失配 → 渲染成功却报 FAIL。**标记正则必须用 `.*` 容忍夹层**：
   `<文件名转义>.*[0-9.]+ (kB|MB)`。横幅 `Output <path>` 行没有大小，不会误杀。
   渲染完成标志是日志里的标记行，**不是 task-notification**（挂起时永远等不到）。
   渲染启动后若链条超过"标记出现
   时间 + 明显余量"仍无 EXIT 行输出，主动查一次日志尾部并 TaskStop 僵尸接力，不要干等用户提示。
6. **后台运行 + 必须开监控网页**：`run_in_background` + 输出重定向到日志文件。
   **渲染启动后，立刻启动渲染监控网页并 present_files 给用户**：
   `node "C:/Users/33113/WorkBuddy/2026-10-04-21-08-00/render-monitor/server.mjs" --dir <日志目录> --port 8788`，
   打开 http://localhost:8788 —— 大字百分比/进度条/速度曲线/阶段流水灯/失败横幅，1s 自动刷新。
   **严禁再用手动轮询日志或聊天文本播报进度**——后台任务完成会自动发 task-notification，
   网页已实时可见，每次轮询都在白耗用户额度（用户已因此多次追责）。
7. **后台任务标准流程（2026-10-10 用户硬规则，最高优先级；2026-10-23 抽为独立 skill）**：
   一切后台任务**禁止向对话输出过程信息**，一律按独立 skill
   [`bg-task-sop`](../bg-task-sop/SKILL.md) 走（watch-bg.mjs 真身已随迁过去）：
   ① 提交：后台跑 + 日志重定向唯一文件，收尾必须输出 `BG_SUCCESS <任务> output=<路径>` /
   `BG_FAIL <任务> reason=<一句话>`；② 健康门：前台 `watch-bg.mjs --gate --check-every 5
   --progress "Rendered ([0-9]+)/"`，输出 `BG_HEALTHY gate-passed` 才算正常启动、才允许下一步，
   BG_FAIL/BG_HANG 立即读日志尾部处理；③ 终局：WorkBuddy 的 task-notification 已实测（分支 A）
   → watcher 不加 --gate 挂后台跟到结束，退出通知即最终定论；其他平台未实测通知 →
   前台阻塞 watcher + BG_RUNNING 接力（分支 B），**禁止幻觉有通知干等**；④ 渲染类照旧开监控网页。
   定论输出：BG_SUCCESS（exit0）/ BG_FAIL（exit1）/ BG_HANG（exit2：日志无增长、进度停滞、超时）。
   **不做 PID 检测**（三平台 PID 语义互不兼容）：存活=日志在增长，静默死亡判 BG_HANG，处理动作相同。
   rend()（第 5 条）保留用于渲染链，其余后台任务一律 watch-bg.mjs。

## 失败恢复（禁止直接重渲）

- 如果报 `remotion-stitch-temp-dir ... No such file or directory`：
  渲染帧/编码其实已完成，找 `<workspace>/tmp/react-motion-render*/pre-encode.mp4`，
  直接用系统 ffmpeg 封装音轨出片：
  `ffmpeg -i pre-encode.mp4 -i audio.mp3 -map 0:v -map 1:a -c:v copy -c:a aac -shortest out.mp4`
- pre-encode.mp4 会随编码进度增长，存在即说明大部分工作可回收。

## 进程与负载纪律（2026-10-05 实测，用户机器死机后追加）

- **前台调用 remotion render 会被 SIGTERM 杀掉**（exit code 1 / Signal SIGTERM，无任何输出）。
  所有 render 一律用 `run_in_background` 提交。
- **禁止在一个 bash 循环里连续多次调用 remotion render 做抽帧**：每次调用都要重启 Chrome +
  重新打包，连续几次直接把用户机器压死（实测 6 次连跑 → 死机，用户追责）。
  要抽帧就 **只跑一次**：渲染整片（或一段连续帧序列 `--sequence`），再从产物里抽帧。
- 抽帧命令优先用系统 ffmpeg 从成片截图，不要再起渲染进程。
- **僵尸后台任务必须主动清理**：卡死的批处理任务会一直挂在任务列表里（实测有一个挂了 1h29m）
  并持续占用机器资源。每次开始新渲染前，先看一遍后台任务列表，用 TaskStop 停掉卡住的任务；
  不要只看自己新提交的那个任务（用户会看到全部任务列表并据此判断）。
- 渲染前确认输出目录已存在（`mkdir -p`）：用 `> 目录/log.txt` 重定向时若目录不存在，
  命令会静默失败、任务却显示"完成"。

## 角色动画构图规则（2026-10-05 踩坑）

- 角色按 **脚底 y 坐标** 定位（`y = feetY - 脚底局部偏移 × 缩放`），不要凭感觉给原点 y，
  否则角色会被画面底部或前景道具裁掉。
- 角色高度应占画面 **35%–50%**：主角色过小（<25%）在手机上看不出表情和动作。
- 场景先画 **地面线**（如 y=900）、再放柜台/道具、最后放角色，保证有明确站立的平面。

## 本机性能基线（2026-10-05 实测）

- 1080p30 波普风格组件，约 0.11 s/帧（10812 帧 ≈ 20.5 分钟），并发用默认值。
- 日文字体（MochiyPopOne / NotoSansJP）从 google/fonts GitHub 下载到 public/fonts，
  用 FontFace + delayRender/continueRender 阻塞加载，catch 里也必须 continueRender。

## 渲染提速方法论（2026-10-05 用户追责后定稿，硬规则）

**用户要求"优化"时的正确流程：列举候选 → 测试片逐项验证 → 保留实测有效项 → 全片只跑一次。
禁止中途停掉正在跑的全片渲染去换参数**（每次停 = 已渲染进度全废；2026-10-05 因反复停跑浪费 70+ 分钟）。

1. **参数实验只用测试片**：`--frames=0-300` 渲 300 帧（约 1 分钟）看总耗时/预估，
   一次只对比一个变量。全片渲染只允许用实测最优配置跑一次。
2. **本机（12 核 + RTX 3050）已验证的配置与收益**：
   - `--concurrency=10` 最优；**12 更慢**（95 帧/150s vs 626 帧/90s，tab 争抢）——不要再试 12。
   - `setJpegQuality(85)`（默认 95）：实测同帧点剩余时间 59m→38m。
   - `--x264-preset=faster`：stitch 编码加速，文件略大。
   - `setChromiumOpenGlRenderer('angle')` + 显卡：GPU 合成（84ms/帧）；**切勿指 swiftshader（1.28-1.9s/帧，差 15 倍）**。
   - `TEMP/TMP→D:\remotion-tmp`：避开 C 盘空间不足与清理。
   - 局部修改用 `--frames=起-止` 分片渲染 + ffmpeg concat（-c copy），分钟级；全量重渲仅用于片头/全局样式改动。
3. **对比必须拿数字说话**：抓两份日志相同帧数点的 `time remaining` 列表对比（grep "Rendered N/"），
   不凭单个热身期预估下结论（热身期 remaining 虚高，易误判"优化无效"）。
