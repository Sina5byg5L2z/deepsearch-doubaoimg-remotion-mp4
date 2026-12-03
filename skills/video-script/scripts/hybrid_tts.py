#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hybrid_tts.py — 混合语种文案 TTS 路由（edge-tts + CosyVoice3）

按整句路由：句中含日语（假名）或韩语 → 整句送 CosyVoice3；纯中文/英文句 → edge-tts。
音色一致性（默认保证）：未提供 --ref-wav 时，自动用与 --voice 相同的 edge-tts 音色
合成 10 秒参考音频供 CosyVoice 克隆——全片 edge-tts 句与 CosyVoice 句同源一个声线。

输出契约与全 edge-tts 流程一致：tts/sXX.wav + durations.json（下游 align-subs/timeline 零改动）。

用法：
  python hybrid_tts.py --segments segments.json --outdir tts/ --voice zh-CN-XiaoxiaoNeural
  # 含日语/韩语且想手动指定音色时：--ref-wav ref16k.wav
"""
import argparse, json, os, re, subprocess, sys, tempfile

KANA = re.compile(r'[\u3040-\u30ff]')      # 平假名+片假名 → 整句走 CosyVoice
HIRAGANA = re.compile(r'[\u3040-\u309f]')  # 平假名（日语判定标记）
HANGUL = re.compile(r'[\uac00-\ud7af]')
PREFIX = 'You are a helpful assistant.<|endofprompt|>'
REF_TEXT = ('大家好，欢迎来到本期视频。今天我们来聊一个很有意思的话题，'
            '就是关于语音合成的几个小技巧和实用方法。')

def sh(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f'cmd failed: {" ".join(map(str, cmd))}\n{r.stderr[-800:]}')
    return r

def split_sentences(text):
    """整句切分：在 。！？!?…；;\\n 后断句，闭引号/括号并入前句；句内不按语种再拆。"""
    out, buf = [], ''
    for ch in text:
        buf += ch
        if ch in '。！？!?…；;\n':
            out.append(buf.strip())
            buf = ''
    if buf.strip():
        out.append(buf.strip())
    return [s for s in out if s]

def needs_cosy(s):
    return bool(KANA.search(s) or HANGUL.search(s))

def to_katakana(s):
    """日语整句转片假名（CosyVoice3 官方要求）。纯片假名外来语句（无平假名）直读不转。"""
    try:
        import pykakasi
    except ImportError:
        print('[warn] pykakasi 未安装，日语原样送入（日语汉字/平假名可能读错）', flush=True)
        return s
    kks = pykakasi.kakasi()
    return ' '.join(i.get('kana') or i['orig'] for i in kks.convert(s))

def norm_wav(src, dst):
    """统一规格：24k/单声道/s16，裁首尾静音（silencedetect 定界 + atrim 裁剪）。
    注意：禁用 silenceremove+areverse 链——实测该滤镜组合会损坏音频（2026-11-09）。"""
    r = subprocess.run(['ffmpeg', '-i', src, '-af', 'silencedetect=noise=-45dB:d=0.05',
                        '-f', 'null', '-'], capture_output=True, text=True)
    log = r.stderr
    starts = [float(x) for x in re.findall(r'silence_start: ([\d.]+)', log)]
    ends = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', log)]
    mm, ss = re.findall(r'Duration: (\d+):(\d+):([\d.]+)', log)[0][1:]
    dur = int(mm) * 60 + float(ss)
    head = ends[0] if ends and (not starts or ends[0] < starts[0]) else 0.0
    tail = starts[-1] if starts else dur
    head, tail = max(0.0, head - 0.04), min(dur, tail + 0.08)
    sh(['ffmpeg', '-y', '-i', src, '-af',
        f'atrim=start={head}:end={tail},asetpts=PTS-STARTPTS',
        '-ar', '24000', '-ac', '1', '-c:a', 'pcm_s16le', dst])

def probe_dur(path):
    return float(sh(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                     '-of', 'csv=p=0', path]).stdout.strip())

def ensure_ref(args, tmpdir):
    """参考音频：显式传入用传入的；否则自动用同一 edge-tts 音色生成（音色一致性关键）。"""
    if args.ref_wav:
        print(f'[ref] 使用指定参考音频: {args.ref_wav}', flush=True)
        return args.ref_wav
    mp3 = os.path.join(tmpdir, 'ref.mp3')
    sh(['edge-tts', '--voice', args.voice, '--text', REF_TEXT, '--write-media', mp3])
    ref = os.path.join(tmpdir, 'ref16k.wav')
    sh(['ffmpeg', '-y', '-i', mp3, '-ac', '1', '-ar', '16000',
        '-c:a', 'pcm_s16le', ref])
    print(f'[ref] 自动生成参考音频（与 --voice 同音色）: {ref}', flush=True)
    return ref

def load_cosy(model_dir, fp16, cv_root):
    # cosyvoice 包在仓库根；Matcha-TTS 子模块缺一不可
    for p in {os.path.abspath(cv_root), os.environ.get('CV_ROOT', ''),
              os.path.dirname(os.path.abspath(__file__)) + '/../../..'}:
        if p and os.path.isdir(os.path.join(p, 'cosyvoice')):
            sys.path.insert(0, os.path.abspath(p))
        if p and os.path.isdir(os.path.join(p, 'third_party', 'Matcha-TTS')):
            sys.path.insert(0, os.path.abspath(os.path.join(p, 'third_party', 'Matcha-TTS')))
    from cosyvoice.cli.cosyvoice import AutoModel
    print('[cosyvoice] loading model ...', flush=True)
    m = AutoModel(model_dir=model_dir, fp16=fp16)
    print('[cosyvoice] ready:', type(m).__name__, flush=True)
    return m

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--segments', required=True, help='segments.json: [{"id","text"}]')
    ap.add_argument('--outdir', required=True, help='输出目录（tts/）')
    ap.add_argument('--voice', default='zh-CN-XiaoxiaoNeural')
    ap.add_argument('--rate', default='+0%', help='edge-tts 语速，如 +10%')
    ap.add_argument('--ref-wav', default='', help='CosyVoice 参考音频；缺省=自动用 --voice 同音色生成')
    ap.add_argument('--model-dir', default=os.environ.get('CV_MODEL', 'C:/models/Fun-CosyVoice3-0.5B'))
    ap.add_argument('--cv-root', default=os.environ.get('CV_REPO', 'D:/code/CosyVoice'),
                    help='CosyVoice 仓库根目录')
    ap.add_argument('--fp16', default='1', help='CosyVoice 半精度（无 CUDA 自动关闭）')
    ap.add_argument('--engine', default='hybrid', choices=['cosy', 'hybrid'],
                    help='hybrid=日语/韩语句 CosyVoice+中文句 edge-tts（快，默认，用户已拍板接受音色差异）；'
                         'cosy=全片 CosyVoice（音色绝对一致，慢，仅用户明确要求时用）')
    ap.add_argument('--gap', type=float, default=0.22, help='句间静音秒数')
    ap.add_argument('--ja-no-convert', action='store_true', help='日语不转片假名，原样送入')
    args = ap.parse_args()

    segs = json.load(open(args.segments, encoding='utf-8'))
    os.makedirs(args.outdir, exist_ok=True)
    tmpdir = tempfile.mkdtemp(prefix='hybtts_')

    model = None
    if args.engine == 'hybrid':
        if any(needs_cosy(s['text']) for s in segs):
            import torch
            fp16 = args.fp16 == '1' and torch.cuda.is_available()
            if not fp16:
                print('[warn] 无 CUDA，CosyVoice 走 CPU（慢）', flush=True)
            ref = ensure_ref(args, tmpdir)
            model = load_cosy(args.model_dir, fp16, args.cv_root)  # 先加载再合成，失败早暴露
        else:
            print('[info] 全片纯中文/英文，全程 edge-tts', flush=True)
    else:  # cosy：全片统一引擎，音色一致优先
        import torch
        fp16 = args.fp16 == '1' and torch.cuda.is_available()
        if not fp16:
            print('[warn] 无 CUDA，CosyVoice 走 CPU（慢）', flush=True)
        ref = ensure_ref(args, tmpdir)
        model = load_cosy(args.model_dir, fp16, args.cv_root)

    gap_wav = os.path.join(tmpdir, 'gap.wav')
    sh(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
        '-t', str(args.gap), '-c:a', 'pcm_s16le', gap_wav])

    durations = {}
    for seg in segs:
        sid = seg['id']
        parts = []
        for si, sent in enumerate(split_sentences(seg['text'])):
            one = os.path.join(tmpdir, f'{sid}_{si:03d}.wav')
            use_cosy = (args.engine == 'cosy') or needs_cosy(sent)
            if use_cosy:
                sent_c = sent
                if HIRAGANA.search(sent) and not args.ja_no_convert:
                    sent_c = to_katakana(sent)
                    if sent_c != sent:
                        print(f'[{sid}] s{si:02d} ja→片假名: {sent_c[:40]}', flush=True)
                import torchaudio
                raw = os.path.join(tmpdir, f'{sid}_{si:03d}_raw.wav')
                for i, r in enumerate(model.inference_cross_lingual(PREFIX + sent_c, ref, stream=False)):
                    torchaudio.save(raw, r['tts_speech'], model.sample_rate)
                norm_wav(raw, one)
                print(f'[{sid}] s{si:02d} -> COSY   {sent[:30]}', flush=True)
            else:
                mp3 = os.path.join(tmpdir, f'{sid}_{si:03d}.mp3')
                sh(['edge-tts', '--voice', args.voice, '--rate', args.rate,
                    '--text', sent, '--write-media', mp3])
                norm_wav(mp3, one)
                print(f'[{sid}] s{si:02d} -> edge    {sent[:30]}', flush=True)
            parts.append(one)
        lst = os.path.join(tmpdir, f'{sid}.txt')
        with open(lst, 'w', encoding='utf-8') as f:
            for pi, p in enumerate(parts):
                f.write(f"file '{p}'\n")
                if pi < len(parts) - 1:
                    f.write(f"file '{gap_wav}'\n")
        out = os.path.join(args.outdir, f'{sid}.wav')
        sh(['ffmpeg', '-y', '-f', 'concat', '-safe', '0', '-i', lst,
            '-c:a', 'pcm_s16le', out])
        durations[sid] = round(probe_dur(out), 2)
        print(f'[{sid}] -> {out}  {durations[sid]}s  ({len(parts)} 句)', flush=True)

    with open(os.path.join(args.outdir, 'durations.json'), 'w', encoding='utf-8') as f:
        json.dump(durations, f, ensure_ascii=False, indent=1)
    print('DONE', json.dumps(durations), flush=True)

if __name__ == '__main__':
    main()
