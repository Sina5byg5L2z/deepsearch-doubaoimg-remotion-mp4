---
name: hybrid-tts
description: 混合语种文案 TTS 路由：名词级路由（默认）——文案里的日语名词（假名串+读音表术语）单独送本地 CosyVoice3，中文块送 edge-tts 拼接；防错读（YOASOBI 读成ヨアソバイ一类）防漏读。当文案含日语名词、要给 Remotion 流水线产 tts/ 音频时使用。触发词：配音、TTS、日语名词、读音表。
license: MIT
metadata:
  version: "2.0"
---

# hybrid-tts · 中日混合配音路由

> 输入：`segments.json`（`[{"id","text"}]`）+ 可选 `terms.json` ｜ 产出：`tts/sXX.wav` + `durations.json` + `ja_terms_report.json` ｜ 下游 `align-subs` / `build-timeline` / `build-audio-mix` 零改动。

## 引擎与模式

| 参数 | 默认 | 说明 |
|---|---|---|
| `--engine` | `hybrid` | `cosy`=全片 CosyVoice（音色绝对一致，慢） |
| `--mode` | `noun` | **名词级路由**：只把日语名词送 CosyVoice，中文块 edge-tts 拼接；`sentence`=旧整句路由（回退用） |
| `--terms` | 空 | 读音表 `[{"term","kana"}]`，登记假名正则检测不到的术语 |
| `--voice` | `zh-CN-XiaoxiaoNeural` | edge-tts 音色；CosyVoice 参考音频缺省自动用同音色生成（音色一致性关键） |
| `--model-dir` | `C:/models/Fun-CosyVoice3-0.5B` | 模型真身 |
| `--cv-root` | `D:/code/CosyVoice` | CosyVoice 仓库（含 `third_party/Matcha-TTS`） |

## 为什么名词级是默认（2026-12-04 用户拍板）

一般配音整段话里只有名词是日语。旧整句路由把含日语的整句都送 CosyVoice，慢且不必要；
而中文 TTS 读假名会出错（实测：YOASOBI 的片假名 ヨアソビ 被读成「ヨアソバイ」）。
名词级路由 = 中文块保 edge-tts 的自然度与速度，日语名词保 CosyVoice 的正确读音。

## 本质：按音系路由，按写法检测

读音正确性取决于**这个词的正确读音属于哪套音系**，与写法无关。TTS 引擎 = 音系 + 发音规则的载体：
- edge-tts 中文音色内置中文音系 + 英文拼读规则 → 英文词必对（RADWIMPS = radical+wimps，纯英文词根）、
  中文词必对（有心论读中文）；没有日文音系 → 日语词必错（假名不认识；罗马字被硬套英文拼读）。
- 路由判据 = 正确读音的音系归属：英文音系→edge-tts，日文音系→CosyVoice3，中文音系→edge-tts。
- 写法只是**检测信号**：假名串=日文音系强信号（正则自动）；罗马字写法（YOASOBI）与英文无法
  自动区分=弱信号，必须 terms 人工登记。terms 登记的不是"罗马音"这个类别，
  而是"正确读音是日文、写法上机器识别不了"的词。

## 防错读/防漏读纪律

1. **罗马字写法的日语词必登记**：YOASOBI 正读是日文（ヨアソビ），不是英文；写成罗马字后假名
   正则命中不了，中文 TTS 又读不对（上期实测 YOASOBI 被读成ヨアソバイ）——必须登记 terms 给
   kana 送 CosyVoice。
2. **英文名词不登记**：Bump of Chicken、Tummy、RADWIMPS 是英文/coined 拉丁名，edge-tts 实测
   读音正确（2026-12-04 用户拍板），原样读英文，不翻译成日文。
3. **汉字歌名默认不登记**：「夢番地」「有心論」这类纯汉字术语假名正则检测不到，**默认让它走中文
   TTS 按中文读**（2026-12-04 用户拍板：有心论/梦番地读中文即可）；UP 明确要日文读音时才登记
   kana（如 夢番地→ゆめばんち、有心論→しんしんろん），读音拿不准先查证再填。
3. **渲染前必核 `ja_terms_report.json`**：逐条核对 `sent_reading`；`terms_not_found` 非空 =
   terms 拼写错或文案漏改，必须处理后重跑。
4. 拿不准读音的术语先查证再填 kana，禁凭印象编读音。

## 名词缓存

同一读音（+同参考音频指纹）**全片只合成一次**，重复出现直接复用；缓存落盘
`tts/noun_cache/<sha1(读音|ref指纹)>.wav`，跨次运行生效，换 `--voice`/`--ref-wav` 自动失效。
报告 `ja_terms_report.json` 的 `noun_cache` 记录命中/新合成次数（如 `{"hit": 2, "miss": 5}`）。

## 输出契约

- `tts/<sid>.wav`：24k/单声道/s16，段间静音 `--gap`（默认 0.22s），名词与中文块之间 `--noun-gap`（默认 0.06s）
- `durations.json`：`{"s01": 8.2, ...}` 实测时长表
- `ja_terms_report.json`：本次送 CosyVoice 的每个名词、读音、读音来源（terms/pykakasi/asis）、未命中术语清单

## 实测记录

- 2026-12-04：noun 模式 + terms（RADWIMPS/YOASOBI/梦番地）用例通过，见会话日志。
- 音色一致性方案与输出契约自 v1（2026-11 混合路由）沿用。
