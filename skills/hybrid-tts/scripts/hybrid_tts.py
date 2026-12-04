#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hybrid_tts.py — 混合语种文案 TTS 路由（edge-tts + CosyVoice3）

noun 模式（默认，2026-12-04 用户拍板）：名词级路由——句中的日语名词（假名串 +
--terms 读音表术语）单独送 CosyVoice3，其余中文块送 edge-tts，逐块拼接。
一般配音整段话里只有名词是日语，不再把含日语的整句送 CosyVoice。
sentence 模式（旧行为，回退用）：句中含日语（假名）或韩语 → 整句送 CosyVoice3。

防错读/漏读纪律（2026-12-04 用户拍板，最终版）：
1. 日文名词 → CosyVoice：假名词串（ヨアソビ 类）自动检测；罗马字写法的日语词（YOASOBI 类，
   正读是日文不是英文）假名正则命中不了，必须登记 terms 给 kana——上期实测中文 TTS 把
   YOASOBI 读成ヨアソバイ，就是这类词。
2. 英文名词（Bump of Chicken、Tummy、RADWIMPS）→ 不登记不路由，edge-tts 原样读英文
   （实测读音正确，不翻译成日文）。
3. 汉字歌名（有心论/夢番地）→ 默认不登记，中文 TTS 按中文读。
4. ja_terms_report.json：本次实际送 CosyVoice 的每个名词及读音、terms 未命中清单，渲染前人工核对。

名词缓存：同一读音（+同参考音频指纹）全片只合成一次，重复出现直接复用缓存
（outdir/noun_cache/，跨次运行生效；换音色/参考音频自动失效）。

音色一致性（默认保证）：未提供 --ref-wav 时，自动用与 --voice 相同的 edge-tts 音色
合成 10 秒参考音频供 CosyVoice 克隆——全片 edge-tts 句与 CosyVoice 句同源一个声线。

输出契约与全 edge-tts 流程一致：tts/sXX.wav + durations.json（下游 align-subs/timeline 零改动）。

用法：
  python hybrid_tts.py --segments segments.json --outdir tts/ --voice zh-CN-XiaoxiaoNeural
  python hybrid_tts.py --segments segments.json --terms terms.json --outdir tts/
  # 旧整句路由：--mode sentence；日语/韩语想手动指定音色时：--ref-wav ref16k.wav
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile

KANA = re.compile(r'[\u3040-\u30ff]')      # 平假名+片假名 → 存在日语
KANA_RUN = re.compile(r'[\u3040-\u30ff][\u3040-\u30ff\u30fb\u30fc]*')  # 连续假名词串（含ー・）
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

def load_terms(path):
    """terms.json: [{"term": "...", "kana": "片假名读音(可选)"}]；kana 缺省时用 pykakasi 转。"""
    if not path:
        return []
    terms = json.load(open(path, encoding='utf-8'))
    for t in terms:
        if not t.get('term'):
            raise ValueError(f'terms.json 存在缺 term 的条目: {t}')
    return sorted(terms, key=lambda t: -len(t['term']))  # 长术语优先，防子串抢先

def find_jp_spans(text, terms):
    """名词级检测：terms 精确匹配（不区分大小写）+ 连续假名词串，返回 [(start,end,原文,显式读音|None)]。"""
    spans = []
    for t in terms:
        for m in re.finditer(re.escape(t['term']), text, re.IGNORECASE):
            spans.append((m.start(), m.end(), m.group(), t.get('kana')))
    for m in KANA_RUN.finditer(text):
        if any(m.start() < e and s < m.end() for s, e, _k, _x in spans):
            continue  # 已被术语覆盖
        spans.append((m.start(), m.end(), m.group(), None))
    spans.sort()
    return spans

def split_by_nouns(text, spans):
    """按名词边界切成 [('cn', 文本, None) | ('jp', 名词, 显式读音|None)] 序列。"""
    out, pos = [], 0
    for s, e, orig, kana in spans:
        if s > pos:
            out.append(('cn', text[pos:s], None))
        out.append(('jp', orig, kana))
        pos = e
    if pos < len(text):
        out.append(('cn', text[pos:], None))
    return out

SPEAKABLE = re.compile(r'[\s。，、；：！？!?…—～·「」『』（）()【】《》\.,;:!?\-\'"]+')

def speakable(txt):
    """去掉标点/空白后还有没有可读字符——只剩标点的块跳过（edge-tts 空文本会 NoAudioReceived）。"""
    return bool(SPEAKABLE.sub('', txt))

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
    注意：禁用 silenceremove+areverse 链——实测该滤镜组合会损坏音频（2026-11-09）。
    阈值 -40dB + 保留边距 0.02/0.05（2026-12-04 调紧）：-45dB 会漏掉 edge-tts
    句首尾 -45~-40dB 的低电平静音，中文↔日文块边界停顿实测 0.28-0.34s 过长。"""
    r = subprocess.run(['ffmpeg', '-i', src, '-af', 'silencedetect=noise=-40dB:d=0.05',
                        '-f', 'null', '-'], capture_output=True, text=True)
    log = r.stderr
    starts = [float(x) for x in re.findall(r'silence_start: ([\d.]+)', log)]
    ends = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', log)]
    mm, ss = re.findall(r'Duration: (\d+):(\d+):([\d.]+)', log)[0][1:]
    dur = int(mm) * 60 + float(ss)
    # 句首静音：silencedetect 报告的第一段静音起始于文件开头时，其 end 就是句首静音的终点。
    # 旧写法 head=ends[0] if ends[0]<starts[0] else 0 在「首尾都有静音」时误判为无句首静音，
    # 导致边界残留 0.2-0.3s（2026-12-04 修复）
    head = 0.0
    if starts and starts[0] < 0.05 and ends:
        head = ends[0]
    tail = starts[-1] if starts else dur
    head, tail = max(0.0, head - 0.02), min(dur, tail + 0.05)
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
                    help='hybrid=按 --mode 路由+中文块 edge-tts（快，默认）；'
                         'cosy=全片 CosyVoice（音色绝对一致，慢，仅用户明确要求时用）')
    ap.add_argument('--mode', default='noun', choices=['noun', 'sentence'],
                    help='noun=名词级路由（默认）：只把日语名词送 CosyVoice，中文块 edge-tts 拼接；'
                         'sentence=旧整句路由：含日语整句送 CosyVoice（回退用）')
    ap.add_argument('--terms', default='',
                    help='读音表 json：[{"term":"YOASOBI","kana":"ヨアソビ"}]，登记罗马字写法的'
                         '日语词（中文 TTS 读不对）；英文名词与汉字歌名默认不登记')
    ap.add_argument('--noun-gap', type=float, default=0.03,
                    help='名词剪辑与中文块之间的额外静音秒数（词块自身裁剪后实际边界≈0.1s）')
    ap.add_argument('--gap', type=float, default=0.22, help='句间静音秒数')
    ap.add_argument('--ja-no-convert', action='store_true', help='日语不转片假名，原样送入')
    args = ap.parse_args()

    segs = json.load(open(args.segments, encoding='utf-8'))
    terms = load_terms(args.terms)
    os.makedirs(args.outdir, exist_ok=True)
    tmpdir = tempfile.mkdtemp(prefix='hybtts_')

    def has_ja(seg):
        return bool(find_jp_spans(seg['text'], terms)) or bool(HANGUL.search(seg['text']))

    model = None
    if args.engine == 'hybrid':
        if any(has_ja(s) for s in segs):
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
    noun_gap_wav = os.path.join(tmpdir, 'noun_gap.wav')
    sh(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
        '-t', str(args.noun_gap), '-c:a', 'pcm_s16le', noun_gap_wav])

    report = {'mode': args.mode, 'engine': args.engine,
              'terms_defined': [t['term'] for t in terms],
              'ja_spans': [], 'terms_not_found': []}
    used_terms = set()

    def synth_cosy(tag, txt):
        import torchaudio
        raw = os.path.join(tmpdir, f'{tag}_raw.wav')
        for i, r in enumerate(model.inference_cross_lingual(PREFIX + txt, ref, stream=False)):
            torchaudio.save(raw, r['tts_speech'], model.sample_rate)
        out = os.path.join(tmpdir, f'{tag}.wav')
        norm_wav(raw, out)
        return out

    def synth_edge(tag, txt):
        mp3 = os.path.join(tmpdir, f'{tag}.mp3')
        sh(['edge-tts', '--voice', args.voice, f'--rate={args.rate}',
            '--text', txt, '--write-media', mp3])
        out = os.path.join(tmpdir, f'{tag}.wav')
        norm_wav(mp3, out)
        return out

    # 名词缓存：同一读音（+同参考音频指纹）全片只合成一次，重复出现直接复用；
    # 缓存落盘在 outdir/noun_cache/，跨次运行也生效（换音色/参考音频自动失效）
    noun_cache_dir = os.path.join(args.outdir, 'noun_cache')
    os.makedirs(noun_cache_dir, exist_ok=True)
    ref_fp = hashlib.sha1(open(ref, 'rb').read()).hexdigest()[:8] \
        if (model is not None and ref and os.path.isfile(ref)) else ''
    cache_stats = {'hit': 0, 'miss': 0}

    def synth_noun(tag, noun_c):
        key = hashlib.sha1(f'{noun_c}|{ref_fp}|v3'.encode('utf-8')).hexdigest()[:16]
        cached = os.path.join(noun_cache_dir, f'{key}.wav')
        if os.path.isfile(cached):
            cache_stats['hit'] += 1
            print(f'[cache] hit  {noun_c}  ({key}.wav)', flush=True)
            return cached
        cache_stats['miss'] += 1
        wav = synth_cosy(tag, noun_c)
        shutil.copyfile(wav, cached)
        print(f'[cache] miss {noun_c}  -> 已入缓存 {key}.wav', flush=True)
        return wav

    durations = {}
    for seg in segs:
        sid = seg['id']
        parts = []
        for si, sent in enumerate(split_sentences(seg['text'])):
            one = os.path.join(tmpdir, f'{sid}_{si:03d}.wav')
            whole_cosy = (args.engine == 'cosy') or (args.mode == 'sentence' and needs_cosy(sent))
            if whole_cosy:
                sent_c = sent
                if HIRAGANA.search(sent) and not args.ja_no_convert:
                    sent_c = to_katakana(sent)
                    if sent_c != sent:
                        print(f'[{sid}] s{si:02d} ja→片假名: {sent_c[:40]}', flush=True)
                one = synth_cosy(f'{sid}_{si:03d}', sent_c)
                print(f'[{sid}] s{si:02d} -> COSY   {sent[:30]}', flush=True)
            else:
                spans = find_jp_spans(sent, terms)
                if not spans:
                    one = synth_edge(f'{sid}_{si:03d}', sent)
                    print(f'[{sid}] s{si:02d} -> edge    {sent[:30]}', flush=True)
                else:
                    # 名词级路由：cn 块 edge-tts，jp 名词 CosyVoice，逐块拼接
                    chunks = split_by_nouns(sent, spans)
                    subs = []
                    for ci, (kind, txt, kana) in enumerate(chunks):
                        tag = f'{sid}_{si:03d}_{ci:02d}'
                        if kind == 'cn':
                            if speakable(txt):
                                subs.append(synth_edge(tag, txt))
                        else:
                            if kana:
                                noun_c, ksrc = kana, 'terms'
                            elif HIRAGANA.search(txt) and not args.ja_no_convert:
                                noun_c = to_katakana(txt)
                                ksrc = 'pykakasi'
                            else:
                                noun_c, ksrc = txt, 'asis'
                            subs.append(synth_noun(tag, noun_c))
                            report['ja_spans'].append(
                                {'sid': sid, 'sentence': si, 'noun': txt,
                                 'sent_reading': noun_c, 'kana_source': ksrc})
                            used_terms.add(txt)
                            print(f'[{sid}] s{si:02d} -> COSY名词 {txt} → {noun_c} ({ksrc})', flush=True)
                    lst = os.path.join(tmpdir, f'{sid}_{si:03d}.txt')
                    with open(lst, 'w', encoding='utf-8') as f:
                        for pi, p in enumerate(subs):
                            f.write(f"file '{os.path.abspath(p)}'\n")
                            if pi < len(subs) - 1:
                                f.write(f"file '{os.path.abspath(noun_gap_wav)}'\n")
                    sh(['ffmpeg', '-y', '-f', 'concat', '-safe', '0', '-i', lst,
                        '-c:a', 'pcm_s16le', one])
                    print(f'[{sid}] s{si:02d} -> noun拼接 ({len(subs)} 块)  {sent[:30]}', flush=True)
            parts.append(one)
        lst = os.path.join(tmpdir, f'{sid}.txt')
        with open(lst, 'w', encoding='utf-8') as f:
            for pi, p in enumerate(parts):
                f.write(f"file '{os.path.abspath(p)}'\n")
                if pi < len(parts) - 1:
                    f.write(f"file '{os.path.abspath(gap_wav)}'\n")
        out = os.path.join(args.outdir, f'{sid}.wav')
        sh(['ffmpeg', '-y', '-f', 'concat', '-safe', '0', '-i', lst,
            '-c:a', 'pcm_s16le', out])
        durations[sid] = round(probe_dur(out), 2)
        print(f'[{sid}] -> {out}  {durations[sid]}s  ({len(parts)} 句)', flush=True)

    with open(os.path.join(args.outdir, 'durations.json'), 'w', encoding='utf-8') as f:
        json.dump(durations, f, ensure_ascii=False, indent=1)

    # 防漏读：定义了但全片没出现的 terms = 可能写错了或文案漏改，显式报出来
    report['terms_not_found'] = [t['term'] for t in terms if t['term'] not in used_terms]
    report['noun_cache'] = cache_stats
    with open(os.path.join(args.outdir, 'ja_terms_report.json'), 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    if report['terms_not_found']:
        print(f"[warn] terms 里定义但全片未命中（检查拼写/文案漏改）: {report['terms_not_found']}", flush=True)
    print(f"[report] 日语名词 {len(report['ja_spans'])} 处（缓存命中 {cache_stats['hit']} / 新合成 {cache_stats['miss']}），已写 {os.path.join(args.outdir, 'ja_terms_report.json')}（渲染前人工核对读音）", flush=True)
    print('DONE', json.dumps(durations), flush=True)

if __name__ == '__main__':
    main()
