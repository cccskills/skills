#!/usr/bin/env python3
"""Bambu Lab の別機種向けに作られた 3MF を、使う機種(0.4mm ノズル)用に変換して別名で保存する。

  python3 -I convert_printer.py 元.3mf 出力.3mf --to "Bambu Lab A1" [--process "0.16mm Optimal @BBL A1"] [--profiles フォルダ]

・変換先は、設定の並びが1本分だけの機種(Bambu Lab A1 / A1 mini / A2L)。元の機種はノズル2本のものも読める。
・機種・工程・フィラメントは、手元の Bambu Studio に付属する純正プロファイル(inherits と include を両方たどる)の値にする。
・作者が変えた工程・フィラメントの設定(different_settings_to_system に載っている項目)は引き継ぐ。機種側の変更は引き継がない。
・ベッドの大きさが違うときは、プレートごとにまとめてベッドの中央へ移す。形・大きさ・向きは変えない。
・元から変換先の機種なら、中身を変えずに写す。

標準ライブラリだけで動き、通信も外部コマンドの実行もしない。
終了コード: 0 成功 / 2 引数や入力の誤り / 3 変換できない形なので何も作らなかった
"""
import argparse, json, math, os, re, shutil, sys, zipfile

PROFILES = ['/Applications/BambuStudio.app/Contents/Resources/profiles/BBL',
            os.path.expanduser('~/Applications/BambuStudio.app/Contents/Resources/profiles/BBL'),
            os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Bambu Studio', 'resources', 'profiles', 'BBL')]
META = {'type', 'name', 'inherits', 'from', 'setting_id', 'instantiation', 'include', 'description', 'filament_id',
        'compatible_printers', 'compatible_prints', 'printer_settings_id', 'print_settings_id', 'filament_settings_id'}
GAP = 1.2                                             # Bambu Studio はプレートを、ベッドの幅の 1.2 倍の間隔で並べる
CFG, MDL, SET = 'Metadata/project_settings.config', '3D/3dmodel.model', 'Metadata/model_settings.config'

ap = argparse.ArgumentParser(description='別機種向けの 3MF を、使う機種用に変換する')
ap.add_argument('src'); ap.add_argument('dst')
ap.add_argument('--to', required=True, help='使う機種(例: "Bambu Lab A1"、"Bambu Lab A1 mini")')
ap.add_argument('--process', help='変換先の純正の工程名を指定する(省くと自動で選ぶ)')
ap.add_argument('--profiles', help='純正プロファイルのフォルダ(.../profiles/BBL)。省くと Bambu Studio の標準の場所を探す')
a = ap.parse_args()
P = next((p for p in ([a.profiles] if a.profiles else PROFILES) if os.path.isdir(os.path.join(p, 'machine'))), None)
if not P: ap.error('Bambu Studio の純正プロファイルが見つかりません。--profiles で場所を指定してください')
if not os.path.isfile(a.src): ap.error('ファイルがありません: ' + a.src)
if os.path.exists(a.dst): ap.error('出力先が既にあります: ' + a.dst)
if not zipfile.is_zipfile(a.src): ap.error('3MF(ZIP)として読めません: ' + a.src)

def stop(msg): print('止めました:', msg); sys.exit(3)
def exists(kind, name): return not re.search(r'[/\\]', name) and os.path.isfile(os.path.join(P, kind, name + '.json'))   # 名前は 3MF から来るので、フォルダの外は見ない
def resolve(kind, name):
    d = json.load(open(os.path.join(P, kind, name + '.json'), encoding='utf-8')); out = {}
    if d.get('inherits'): out.update(resolve(kind, d['inherits']))
    for i in d.get('include', []): out.update(resolve(kind, i))
    out.update(d); return out
def prof(kind, name): return {k: v for k, v in resolve(kind, name).items() if k not in META} if exists(kind, name) else {}
def norm(k, v):
    def one(x):
        x = str(x)
        if k.endswith('_density') or x == '0%': x = x.rstrip('%')
        if k in ('best_object_pos', 'default_wipe_tower_pos'): return [float(q) for q in re.split('[x,]', x)]
        try: return float(x)
        except ValueError: return x
    return [one(x) for x in (v if isinstance(v, list) else [v])]

NEW = a.to + ' 0.4 nozzle'
if not exists('machine', NEW): stop('純正プロファイルに無い機種です: %s' % a.to)
def fits(kind, name): return exists(kind, name) and NEW in resolve(kind, name).get('compatible_printers', [])
def listing(kind, head): return [f[:-5] for f in sorted(os.listdir(os.path.join(P, kind))) if f.startswith(head) and f.endswith('.json') and fits(kind, f[:-5])]

z = zipfile.ZipFile(a.src); names = z.namelist()
if any(f not in names for f in (CFG, MDL, SET)): stop('Bambu Studio のプロジェクトの設定が入っていない 3MF です')
d = json.loads(z.read(CFG)); src = d.get('printer_model', '?')
if any(n.endswith('.gcode') for n in names): stop('スライス済みの G-code が入っています。スライス前のプロジェクトを使ってください')
if src == a.to:
    if a.process: stop('元から %s 用です。工程だけを変えるときは、Bambu Studio の画面で選んでください' % src)
    shutil.copyfile(a.src, a.dst); print('もともと %s 用です。中身を変えずに写しました: %s' % (src, a.dst)); sys.exit(0)
if set(map(str, d['nozzle_diameter'])) != {'0.4'}: stop('元のデータのノズルが 0.4mm ではありません: %s' % d['nozzle_diameter'])
M1 = prof('machine', NEW)
if len(M1['nozzle_diameter']) != 1 or len(prof('process', M1['default_print_profile']).get('print_extruder_variant', [''])) != 1:
    stop('%s への変換には対応していません(設定がノズルの種類ごとに並ぶ機種)。Bambu Studio の画面で機種を切り替えてください' % a.to)
bed = [tuple(map(float, q.split('x'))) for q in M1['printable_area']]
BW, BH, TALL = max(q[0] for q in bed), max(q[1] for q in bed), float(M1['printable_height'])
if not exists('machine', src + ' 0.4 nozzle'): stop('元の機種が Bambu Lab の純正プロファイルにありません: %s' % src)

# ---- 設定 ----
n = len(d['filament_settings_id']); idx = d.get('filament_self_index') or [str(i + 1) for i in range(n)]
multi = len(d['nozzle_diameter']) > 1 or len(idx) > n   # 設定がノズルやその種類ごとに並んでいる機種
diff = d.get('different_settings_to_system') or [''] * (n + 2)
keys = lambda s: {k for k in s.split(';') if k}
parents = d.get('inherits_group') or [''] * (n + 2)
M0 = prof('machine', src + ' 0.4 nozzle')

p_old = parents[0] or d['print_settings_id']
def pick_process():
    if a.process: return a.process if fits('process', a.process) else stop('%s では使えない工程です: %s' % (a.to, a.process))
    same = listing('process', p_old.split(' @')[0] + ' @')
    if same: return same[0]
    lh = float((prof('process', p_old) or d)['layer_height'])   # 同じ名前が無ければ、同じ積層ピッチから選ぶ
    c = [x for x in listing('process', '%.2fmm' % lh) if ('High Quality' in x) == ('High Quality' in p_old) and 'Strength' not in x]
    return c[0] if c else stop('「%s」に当たる %s の工程が見つかりません。--process で指定してください' % (p_old, a.to))
p_new = pick_process()
P0, P1 = prof('process', p_old), prof('process', p_new)

def pick_filament(i):
    old = parents[i + 1] or d['filament_settings_id'][i]
    for base in (old.split(' @')[0], 'Generic ' + d['filament_type'][i]):
        c = listing('filament', base + ' @') + ([base] if fits('filament', base) else [])
        if c: return old, c[0]
    stop('「%s」に当たる %s のフィラメントが見つかりません' % (old, a.to))
fil = [pick_filament(i) for i in range(n)]
F0, F1 = [prof('filament', o) for o, _ in fil], [prof('filament', w) for _, w in fil]
fkeys = set().union(*F1); log = []

def put(k, v):
    if k in d and norm(k, d[k]) == norm(k, v) and (isinstance(d[k], list) == isinstance(v, list)): return
    if k in ('best_object_pos', 'default_wipe_tower_pos'): v = v.replace('x', ',')
    if k not in d or any(x not in norm(k, v) for x in norm(k, d[k])): log.append((k, d.get(k), v))  # 本数だけの違いは記録しない
    d[k] = v
def apply(A, B, mine, skip):
    for k, v in B.items():
        if k in skip: continue
        if k in mine and k in d:                      # 作者の変更。値が並んでいるときは先頭だけ取る
            if isinstance(v, list) and isinstance(d[k], list) and len(d[k]) != len(v): d[k] = d[k][:len(v)]
        elif k in d or A.get(k) != v: put(k, v)       # 元に無く機種差も無い項目は足さない(旧名の項目が混ざるため)
mine = keys(diff[0])
apply(P0, P1, mine, fkeys | set(M1) | {'pre_start_fan_time'})  # 工程にも書かれているがフィラメントの項目
apply(M0, M1, set(), fkeys)
for k in set(M0) - set(M1) - fkeys - set(P1) | {'nozzle_type', 'unprintable_filament_types'}: d.pop(k, None)

def own(k, i, L):
    v = d.get(k)
    if not isinstance(v, list): return None
    if len(v) == n * L: return v[i * L:(i + 1) * L]
    if L == 1 and len(v) == len(idx): return [v[idx.index(str(i + 1))]]
    return None
for k in sorted(fkeys):
    vals = []; change = False
    for i in range(n):
        v = F1[i].get(k)
        if v is None: break
        v = v if isinstance(v, list) else [v]; cur = own(k, i, len(v))
        if k in keys(diff[i + 1]) and cur: vals += cur
        else: vals += v; change |= F0[i].get(k) != F1[i].get(k)
    else:
        if k in d and isinstance(d[k], list): put(k, vals)
        elif k not in d and change: put(k, vals)
if 'filament_self_index' in d: d['filament_self_index'] = [str(i + 1) for i in range(n)]
if multi:                                             # 並びを1本分にする
    d['flush_volumes_matrix'] = ['0' if i % (n + 1) == 0 else v for i, v in enumerate(d['flush_volumes_matrix'][:n * n])]
    for k, v in {'flush_multiplier': 1, 'flush_multiplier_fast': 1}.items():
        if isinstance(d.get(k), list): d[k] = d[k][:v]
    for k, v in {'nozzle_volume_type': ['Standard'], 'extruder_nozzle_count': ['1'], 'extruder_nozzle_diameter': ['0.4'],
                 'extruder_nozzle_slot': ['0'], 'extruder_nozzle_volume_type': ['Standard'], 'extruder_nozzle_stats': ['Standard#1'],
                 'extruder_nozzle_stats_new': ['Standard#1'], 'filament_map': ['1'] * n, 'filament_volume_map': ['0'] * n,
                 'filament_nozzle_map': ['0'] * n}.items():
        if k in d: d[k] = v
d['printer_settings_id'], d['print_settings_id'] = NEW, p_new
d['filament_settings_id'] = [w for _, w in fil]; d['print_compatible_printers'] = [NEW]
d['different_settings_to_system'] = [diff[0]] + diff[1:n + 1] + ['']
d['inherits_group'] = [p_new if mine else ''] + [fil[i][1] if diff[i + 1] else '' for i in range(n)] + ['']

# ---- 配置 ----
def parse(path, cache={}):
    if path not in cache:
        t = z.read(path.lstrip('/')).decode(); o = {}
        for m in re.finditer(r'<object id="(\d+)".*?</object>', t, re.S):
            g = m.group(0)
            o[m.group(1)] = ([tuple(map(float, v)) for v in re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', g)],
                             re.findall(r'<component\s[^>]*>', g))
        cache[path] = o
    return cache[path]
IDT = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]
def mat(s): m = re.search(r'transform="([^"]+)"', s); return [float(x) for x in m.group(1).split()] if m else IDT
def mul(v, t): x, y, w = v; return tuple(x * t[j] + y * t[3 + j] + w * t[6 + j] + t[9 + j] for j in range(3))
def points(path, oid, depth=0):
    if depth > 20: stop('部品の入れ子が深すぎます')
    vs, comps = parse(path)[oid]; out = list(vs)
    for c in comps:
        q = re.search(r'p:path="([^"]+)"', c); t = mat(c)
        out += [mul(v, t) for v in points(q.group(1) if q else path, re.search(r'objectid="(\d+)"', c).group(1), depth + 1)]
    return out
def box(pts): c = list(zip(*pts)); return [min(c[0]), min(c[1]), max(c[0]), max(c[1]), max(c[2])]

area = [tuple(map(float, q.split('x'))) for q in json.loads(z.read(CFG))['printable_area']]
ow, oh = max(q[0] for q in area), max(q[1] for q in area)
model, sett = z.read(MDL).decode(), z.read(SET).decode()
plates = [re.findall(r'key="object_id" value="(\d+)"\s*/>\s*<metadata key="instance_id" value="(\d+)"', q) for q in re.findall(r'<plate>.*?</plate>', sett, re.S)]
cols = math.ceil(math.sqrt(len(plates))); home = {tuple(x): i for i, q in enumerate(plates) for x in q}
seen = {}; items = []
for m in re.finditer(r'<item\s[^>]*>', model):
    if 'transform=' not in m.group(0): stop('位置の書かれていない物体があります')
    o = re.search(r'objectid="(\d+)"', m.group(0)).group(1); k = seen.get(o, 0); seen[o] = k + 1
    items.append((m, o, home.get((o, str(k)))))
move = {}; local = {}
for i in range(len(plates)):
    bs = [box([mul(v, mat(m.group(0))) for v in points(MDL, o)]) for m, o, pl in items if pl == i]
    if not bs: continue
    c, rw = i % cols, i // cols; ox, oy = c * ow * GAP, -rw * oh * GAP
    b = [min(q[0] for q in bs) - ox, min(q[1] for q in bs) - oy, max(q[2] for q in bs) - ox, max(q[3] for q in bs) - oy]
    w, h, t = b[2] - b[0], b[3] - b[1], max(q[4] for q in bs)
    if w > BW or h > BH or t > TALL: stop('プレート%d が %s に載りません(%.0f×%.0f×高さ%.0fmm)。縮小や分割はしていません' % (i + 1, a.to, w, h, t))
    keep = (ow, oh) == (BW, BH) and min(b) >= 0 and b[2] <= BW and b[3] <= BH
    dx, dy = (0.0, 0.0) if keep else (BW / 2 - (b[0] + b[2]) / 2, BH / 2 - (b[1] + b[3]) / 2)
    move[i] = (dx, dy, c * BW * GAP - ox, -rw * BH * GAP - oy)
    local[i] = [(q[0] - ox + dx, q[1] - oy + dy, q[2] - ox + dx, q[3] - oy + dy) for q in bs]
    print('プレート%d: 物体%d 全体 %.1f×%.1f×高さ%.1fmm %s' % (i + 1, len(bs), w, h, t, '配置はそのまま' if keep else '中央へ移動(%+.1f, %+.1f)' % (dx, dy)))
out = []; last = 0
for m, o, pl in items:
    if pl not in move: print('注意: どのプレートにも載っていない物体があります(id %s)。位置は変えていません' % o); continue
    t = mat(m.group(0)); dx, dy, px, py = move[pl]; raw = re.search(r'transform="([^"]+)"', m.group(0)).group(1).split()
    raw[9], raw[10] = '%.6f' % (t[9] + dx + px), '%.6f' % (t[10] + dy + py)
    out += [model[last:m.start()], re.sub(r'transform="[^"]+"', lambda _: 'transform="%s"' % ' '.join(raw), m.group(0))]; last = m.end()
model = ''.join(out) + model[last:]
if str(d.get('enable_prime_tower')) == '1' and 'wipe_tower_x' in d:
    # 色替え用の塔。実測で指定位置の -4〜幅+9mm を占める(幅35で44mm角)。ベッドの内側で、造形物から5mm以上離れた最寄りに置く
    tw = float(d.get('prime_tower_width', 35)); lo, hx, hy = 10.0, BW - tw - 20, BH - tw - 20
    def place(i, x, y):
        free = lambda p: all(p[0] + tw + 12 < b[0] - 5 or p[0] - 4 > b[2] + 5 or p[1] + tw + 12 < b[1] - 5 or p[1] - 4 > b[3] + 5 for b in local.get(i, []))
        q = (min(max(x, lo), hx), min(max(y, lo), hy))
        g = [q] + sorted(((lo + 5 * u, lo + 5 * v) for u in range(int((hx - lo) / 5) + 1) for v in range(int((hy - lo) / 5) + 1)), key=lambda p: (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2)
        r = next((p for p in g if free(p)), None)
        if r is None and n > 1: print('注意: プレート%d は色替え用の塔を、造形物から離して置ける場所がありません。色替えがあるなら、印刷前に画面で配置を直してください' % (i + 1))
        return r or q
    lst = isinstance(d['wipe_tower_x'], list); X, Y = (d[k] if lst else [d[k]] for k in ('wipe_tower_x', 'wipe_tower_y'))
    pos = [place(i, float(x) + move.get(i, (0, 0))[0], float(y) + move.get(i, (0, 0))[1]) for i, (x, y) in enumerate(zip(X, Y))]
    X, Y = ['%g' % p[0] for p in pos], ['%g' % p[1] for p in pos]
    d['wipe_tower_x'], d['wipe_tower_y'] = (X, Y) if lst else (X[0], Y[0])
if multi:
    sett = re.sub(r'(key="filament_maps" value=")[^"]*', lambda m: m.group(1) + ' '.join(['1'] * n), sett)
    sett = re.sub(r'(key="filament_volume_maps" value=")[^"]*', lambda m: m.group(1) + ' '.join(['0'] * n), sett)
for b in re.findall(r'key="bed_type" value="([^"]*)"', sett): print('注意: プレート個別の種類指定があります:', b)

new = {CFG: json.dumps(d, indent=4, ensure_ascii=False), MDL: model, SET: sett}
for i, (dx, dy, _, _) in move.items():
    f = 'Metadata/plate_%d.json' % (i + 1)
    if f in names:
        q = json.loads(z.read(f)); sh = lambda b: [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy]
        if 'bbox_all' in q: q['bbox_all'] = sh(q['bbox_all'])
        for e in q.get('bbox_objects', []): e['bbox'] = sh(e['bbox'])
        new[f] = json.dumps(q, separators=(',', ':'))
with zipfile.ZipFile(a.dst, 'x', zipfile.ZIP_DEFLATED) as w:
    for e in z.infolist(): w.writestr(e, new[e.filename].encode() if e.filename in new else z.read(e))

print('機種: %s -> %s' % (src, a.to)); print('工程: %s -> %s' % (p_old, p_new))
for o, w_ in dict.fromkeys(fil): print('フィラメント: %s -> %s' % (o, w_))
print('引き継いだ作者の変更:', ';'.join(x for x in diff[:n + 1] if x) or 'なし')
if diff[-1]: print('引き継がなかった機種側の変更:', diff[-1])
short = lambda v: json.dumps(v, ensure_ascii=False)[:40]
for k, x, y in log: print('  %s: %s -> %s' % (k, short(x), short(y)))
print('保存:', a.dst)
