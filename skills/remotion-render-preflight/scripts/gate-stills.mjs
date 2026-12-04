#!/usr/bin/env node
// gate-stills.mjs — Remotion 内容级质量门·批量抽帧（单浏览器复用，零全片渲染）
//
// 为什么存在（2026-12-04 事故）：
//   门禁抽帧绝不允许"先渲一部全片再 ffmpeg 抽帧"——那等于把门禁建在第二次全渲上
//   （实测多烧 29 分钟 + 成品降级）。正确路径 = 本脚本：openBrowser 起【一次】Chrome，
//   循环 renderStill({puppeteerInstance}) 复用同一浏览器渲任意多帧，帧数无上限。
//   API 兼容性已实测：@remotion/renderer 4.0.534（puppeteerInstance/scale/publicDir 均在）。
//
// 用法:
//   node gate-stills.mjs <entryPoint> <compositionId> <outDir> <framesFile> [scale] [publicDir]
//   framesFile: 每行一个帧号（从 timeline.json × fps 推导，禁止拍脑袋均匀撒点）
//   publicDir:  【字体/静态资源 404 时必须显式传】bundle() 不读 remotion.config.js，
//              config 里的 setPublicDir 只对 CLI 生效；工程字体放 public/ 下时
//              必须把 <工程>/public 作为第 6 参数传入，否则 FontFace 404 静默回退
//              系统字体，版面目测失真（font 宽度/换行都会变）。
// 退出码: 全部成功 = GATE_STILLS_DONE；任一失败 = GATE_STILLS_FAIL（退出码 1）
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

// @remotion/* 从【当前工作目录】解析（cwd 必须 = Remotion 工程根，即 node_modules 所在地），
// 脚本本体放在 skill 目录里也能工作
const req = createRequire(path.join(process.cwd(), 'noop.js'));
const { bundle } = req('@remotion/bundler');
const { openBrowser, renderStill, selectComposition } = req('@remotion/renderer');

const [,, entry, compId, outDir, framesFile, scaleArg, publicDirArg] = process.argv;
if (!entry || !compId || !outDir || !framesFile) {
  console.error('用法: node gate-stills.mjs <entry> <compId> <outDir> <framesFile> [scale] [publicDir]');
  process.exit(1);
}
const scale = scaleArg ? Number(scaleArg) : 1;
const frames = fs.readFileSync(framesFile, 'utf-8')
  .split(/\r?\n/).map(s => s.trim()).filter(Boolean).map(Number);
if (!frames.length) { console.error('GATE_STILLS_FAIL reason=framesFile empty'); process.exit(1); }
fs.mkdirSync(outDir, { recursive: true });

console.log(`[gate] bundling ${entry} ...`);
let t0 = Date.now();
const serveUrl = await bundle({
  entryPoint: path.resolve(entry),
  onProgress: () => {},
  ...(publicDirArg ? { publicDir: path.resolve(publicDirArg) } : {}),
});
console.log(`[gate] bundle done in ${((Date.now() - t0) / 1000).toFixed(1)}s`);

const composition = await selectComposition({ serveUrl, id: compId });
console.log(`[gate] composition ${compId}: ${composition.width}x${composition.height} @${composition.fps}fps, ${composition.durationInFrames}f`);

console.log('[gate] opening browser (ONCE for all frames) ...');
const browser = await openBrowser({ chromiumOptions: { gl: 'angle' } });

const fails = [];
t0 = Date.now();
for (const fr of frames) {
  const out = path.join(outDir, `g_${fr}.jpg`);
  try {
    await renderStill({
      composition,
      serveUrl,
      frame: fr,
      output: out,
      imageFormat: 'jpeg',
      jpegQuality: 90,
      overwrite: true,
      scale,
      puppeteerInstance: browser,
    });
    console.log(`[gate] ok  frame=${fr}  (${((Date.now() - t0) / 1000).toFixed(1)}s cum)`);
  } catch (e) {
    fails.push(fr);
    console.error(`[gate] FAIL frame=${fr}: ${String(e).slice(0, 140)}`);
  }
}
await browser.close({ silent: true });
if (fails.length) {
  console.error(`GATE_STILLS_FAIL count=${fails.length} frames=${fails.join(',')}`);
  process.exit(1);
}
console.log(`GATE_STILLS_DONE frames=${frames.length} scale=${scale}`);
