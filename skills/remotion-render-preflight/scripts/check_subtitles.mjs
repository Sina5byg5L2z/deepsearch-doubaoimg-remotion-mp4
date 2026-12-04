#!/usr/bin/env node
// check_subtitles.mjs — 字幕构建规范校验（零渲染，质量门第 0 项）
//
// 为什么存在：字幕行数若不限上限，行数 = f(句子长度)，字幕条高度变成变量，
//   "字幕变高压住画面内容"在渲染帧才被人眼发现 = 门禁失效。所有行数/行宽/时长
//   约束必须在构建期（timeline 生成后、渲染前）机器校验，违规即构建失败。
//
// 两种模式：
//   ① meta 模式（推荐）：timeline.json 内含 subFontPx/subUsablePx/subFontPath（由
//      构建脚本用真实字体度量反解写入）→ 本脚本用同一字体文件 px 级复测，无任何代理。
//      约定从【工程根】执行（fontkit 从工程 node_modules 解析、字体按 cwd/public/ 解析），
//      或用 --font 指定字体绝对路径。
//   ② 代理模式（无 meta 的旧 timeline）：--max-line-chars 直给或 --usable-width +
//      --font-size 几何推导，字符宽按全角1/半角0.5 估算——只作粗检，精度弱于 meta 模式。
//
// 用法:
//   node check_subtitles.mjs --timeline <timeline.json> [--font <字体绝对路径>]
//        [--max-lines 2] [--max-cps 9] [--min-cue-dur 1] [--json]
//   （代理模式追加：[--usable-width 1580 --font-size 38 | --max-line-chars 16]）
//
// 退出码: 0 = 通过（可含 WARN）；1 = 存在 FAIL 违规（逐条列出）；2 = 用法/输入错误
// 输出结尾固定标记：SUBTITLE_CHECK_PASS / SUBTITLE_CHECK_FAIL（供看门狗/链条匹配）
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const args = process.argv.slice(2);
const opt = {};
for (let i = 0; i < args.length; i++) {
  if (args[i].startsWith('--')) opt[args[i].slice(2)] = args[i + 1]?.startsWith('--') ? true : args[i + 1];
}
const tlPath = opt['timeline'];
if (!tlPath || typeof tlPath !== 'string') {
  console.error('用法: node check_subtitles.mjs --timeline <timeline.json> [--font <绝对路径>] [--max-lines 2] [--max-cps 9] [--min-cue-dur 1] [--json]');
  process.exit(2);
}
const MAX_LINES = Number(opt['max-lines'] ?? 2);
const MAX_CPS = Number(opt['max-cps'] ?? 9);
const MIN_CUE_DUR = Number(opt['min-cue-dur'] ?? 1);
const AS_JSON = opt['json'] === true || opt['json'] === 'true';

let tl;
try { tl = JSON.parse(fs.readFileSync(tlPath, 'utf-8')); }
catch (e) { console.error(`SUBTITLE_CHECK_FAIL reason=读取失败 ${e.message}`); process.exit(2); }
const cues = tl.subtitles;
if (!Array.isArray(cues) || !cues.length) { console.error('SUBTITLE_CHECK_FAIL reason=subtitles 为空或缺失'); process.exit(2); }

/* ---------- 宽度度量 ---------- */
const half = /[\x00-\xff]/;
let widthEm;               // (text) => em/字宽（统一单位）
let label;
if (tl.subFontPx && tl.subFontPath) {
  // meta 模式：真实字体度量
  const req = createRequire(path.join(process.cwd(), 'noop.js'));
  const fontkit = req('fontkit');
  const fontPath = opt['font'] || path.join(process.cwd(), 'public', tl.subFontPath);
  const font = fontkit.openSync(fontPath);
  const upem = font.unitsPerEm;
  const cache = new Map();
  const emOf = (t) => { if (!cache.has(t)) cache.set(t, font.layout(t).advanceWidth / upem); return cache.get(t); };
  widthEm = emOf;
  label = `meta(px) 字号=${tl.subFontPx}px 行宽上限=${tl.subUsablePx}px 字体=${tl.subFontPath}`;
} else {
  // 代理模式：全角1/半角0.5
  let maxLineChars = Number(opt['max-line-chars'] ?? 16);
  if (opt['usable-width'] !== undefined && opt['font-size'] !== undefined)
    maxLineChars = Math.floor(Number(opt['usable-width']) / Number(opt['font-size']));
  widthEm = (s) => [...s].reduce((a, ch) => a + (half.test(ch) ? 0.5 : 1), 0);
  label = `代理(全角) 行宽上限=${maxLineChars}字宽`;
  var MAX_LINE_CHARS = maxLineChars;
}
const lineOver = (t) => tl.subFontPx
  ? widthEm(t) * tl.subFontPx > tl.subUsablePx + 0.5
  : widthEm(t) > MAX_LINE_CHARS;
const cueEm = (lines) => lines.reduce((a, l) => a + widthEm(l), 0);

/* ---------- 逐条校验 ---------- */
const fails = [], warns = [];
cues.forEach((c, idx) => {
  const dur = c.to - c.from;
  const lines = c.lines || [];
  const id = `#${idx} [${c.from.toFixed(2)}→${c.to.toFixed(2)}s]`;
  if (lines.length > MAX_LINES)
    fails.push(`${id} 行数=${lines.length} > ${MAX_LINES}：${lines.join(' / ')}`);
  lines.forEach((l) => {
    if (lineOver(l)) fails.push(`${id} 行宽超限：「${l}」`);
  });
  const cps = cueEm(lines) / dur;
  if (cps > MAX_CPS) fails.push(`${id} 阅读速度=${cps.toFixed(1)}字宽/秒 > ${MAX_CPS}`);
  if (dur < MIN_CUE_DUR - 1e-6) fails.push(`${id} 时长=${dur.toFixed(2)}s < ${MIN_CUE_DUR}s 下限`);
  if (lines.length === 2) {
    const w1 = widthEm(lines[0]), w2 = widthEm(lines[1]);
    if (w1 > w2 * 1.3) warns.push(`${id} 倒金字塔：上行${w1.toFixed(1)} > 下行${w2.toFixed(1)}`);
  }
});

const out = {
  timeline: tlPath, mode: tl.subFontPx ? 'meta(px)' : 'proxy(全角)', cues: cues.length,
  maxLines: MAX_LINES, maxCps: MAX_CPS, minCueDur: MIN_CUE_DUR,
  failCount: fails.length, warnCount: warns.length, fails, warns,
};
if (AS_JSON) console.log(JSON.stringify(out, null, 1));
else {
  console.log(`[subtitle-check] cues=${out.cues} ${label} 阈值: 行数≤${MAX_LINES} 速度≤${MAX_CPS}字宽/s 时长≥${MIN_CUE_DUR}s`);
  if (fails.length) { console.log(`\n===== FAIL ×${fails.length} =====`); fails.forEach((f) => console.log('  ' + f)); }
  if (warns.length) { console.log(`\n===== WARN ×${warns.length} =====`); warns.forEach((w) => console.log('  ' + w)); }
  console.log(fails.length
    ? `\nSUBTITLE_CHECK_FAIL fail=${fails.length} warn=${warns.length}`
    : `\nSUBTITLE_CHECK_PASS fail=0 warn=${warns.length}`);
}
process.exit(fails.length ? 1 : 0);
