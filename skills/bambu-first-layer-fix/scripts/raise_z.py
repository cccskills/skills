#!/usr/bin/env python3
"""Bambu Studio の 3MF の Z 補正(G29.1)を、純正値から指定の幅だけ上げて別名で保存する。
頼まれたときは、1層目の流量比(initial_layer_flow_ratio)も一緒に下げる。

  python3 -I raise_z.py 元.3mf 出力.3mf --raise 0.04 [--first-layer-flow 0.93] [--bed "Textured PEI Plate"] [--dry-run]
  python3 -I raise_z.py --check スライス済み.gcode.3mf   (補正値と1層目の流量比を表示するだけ)

標準ライブラリだけで動き、通信も外部コマンドの実行もしない。
終了コード: 0 成功 / 2 引数や入力の誤り / 3 補正済み、または読み解けない形なので何もしなかった
"""
import argparse
import json
import os
import re
import sys
import zipfile

CONFIG = 'Metadata/project_settings.config'
MARK = '; z raised by'
KEYS = ['machine_end_gcode', 'machine_start_gcode']
MAX_RAISE = 0.2
FLOW = 'initial_layer_flow_ratio'
MIN_FLOW = 0.85
NUM = r'[+-]?\d+(?:\.\d+)?'
TRIM = re.compile(r'^(\s*G29\.1\s+Z)(?:\{\s*(' + NUM + r')\s*\}|(' + NUM + r'))(.*)$')

TOKEN = re.compile(r'\{\s*(if|elsif|else|endif)\b')


class Stop(Exception):
    """書き換えずに止める。"""


def fmt(x):
    s = ('%.3f' % x).rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def raise_start(gcode, up):
    """開始 G-code を書き換え、(新しい G-code, 変更の説明) を返す。"""
    if MARK in gcode:
        raise Stop('このスクリプトで補正済みです')
    lines = gcode.split('\n')
    out, log, stack = [], [], []
    for no, line in enumerate(lines, 1):
        code = line.strip()
        if 'G29.1' in code.split(';')[0]:
            m = TRIM.match(line)
            if not m:
                raise Stop('%d 行目の G29.1 を読み解けません: %s' % (no, code))
            if 'clear z-trim' in line:
                out.append(line)
                continue
            old = float(m.group(2) or m.group(3))
            new = '%s{%s}%s %s %s' % (m.group(1), fmt(old + up), m.group(4).rstrip(), MARK, fmt(up))
            log.append('%s -> Z{%s}' % (code, fmt(old + up)))
            out.append(new)
            for s in stack:
                s['trim'] = True
            continue
        # 条件は 1 行に複数並ぶことも、命令と同じ行に書かれることもあるので、出てくる順に数える
        for tok in TOKEN.finditer(line):
            kind = tok.group(1)
            if kind == 'if':
                stack.append({'trim': False, 'else': False})
                continue
            if not stack:
                raise Stop('%d 行目: {if} と {endif} の対応が取れません' % no)
            if kind == 'else':
                stack[-1]['else'] = True
            elif kind == 'endif':
                s = stack.pop()
                # G29.1 を含むのに {else} がない分岐: それ以外の条件では補正 0 のままなので、そこも上げる
                if s['trim'] and not s['else']:
                    if not code.startswith('{endif}'):
                        raise Stop('%d 行目の分岐を読み解けません: %s' % (no, code))
                    pad = line[:len(line) - len(line.lstrip())]
                    out += [pad + '{else}', '%sG29.1 Z{%s} %s %s' % (pad, fmt(up), MARK, fmt(up))]
                    log.append('(それ以外の条件: 補正なし) -> Z{%s}' % fmt(up))
        out.append(line)
    if stack:
        raise Stop('{if} と {endif} の対応が取れません')
    if not log:
        raise Stop('開始 G-code に G29.1 の補正がありません(Bambu Lab 以外の機種か、対象外の形です)')
    return '\n'.join(out), log


def jstr(s):
    return json.dumps(s, ensure_ascii=False)


def set_string(text, key, old, new):
    """JSON を作り直さず、その値だけを置き換える(ほかのバイトを変えないため)。"""
    for dump in (jstr, json.dumps):
        pat = re.compile(re.escape(json.dumps(key)) + r'(\s*:\s*)' + re.escape(dump(old)))
        if len(pat.findall(text)) == 1:
            return pat.sub(lambda m: json.dumps(key) + m.group(1) + dump(new), text)
    raise Stop('%s を設定ファイルの中で特定できません' % key)


def patch(text, up, bed, flow=None):
    d = json.loads(text)
    for k in KEYS:
        if not isinstance(d.get(k), str):
            raise Stop('%s がありません' % k)
    start, end = d[KEYS[1]], d[KEYS[0]]
    if 'G29.1' in end:
        raise Stop('終了 G-code に G29.1 があります。補正済みのファイルのようです')
    new_start, log = raise_start(start, up)
    new_end = end + ('' if end.endswith('\n') or not end else '\n') + 'G29.1 Z0 ; reset z-trim\n'
    text = set_string(text, KEYS[1], start, new_start)
    text = set_string(text, KEYS[0], end, new_end)
    if flow is not None:
        cur_flow = d.get(FLOW)
        if not isinstance(cur_flow, str):
            raise Stop('%s がありません。この版の Bambu Studio の設定では1層目の流量比を変えられません' % FLOW)
        try:
            stock = float(cur_flow) == 1
        except ValueError:
            raise Stop('%s を読み解けません: %r' % (FLOW, cur_flow))
        if not stock:
            raise Stop('1層目の流量比が既に %s です。重ねて下げません' % cur_flow)
        text = set_string(text, FLOW, cur_flow, fmt(flow))
    if bed and bed != d.get('curr_bed_type'):
        if 'curr_bed_type' not in d:
            raise Stop('curr_bed_type がありません')
        text = set_string(text, 'curr_bed_type', d['curr_bed_type'], bed)

    # 画面は、この一覧に載っていない変更を純正値に戻す。形は [工程, フィラメント..., プリンター]
    name = 'different_settings_to_system'
    fil = d.get('filament_settings_id')
    size = 2 + (len(fil) if isinstance(fil, list) else 1)
    cur = d.get(name)
    if cur is not None and (not isinstance(cur, list) or len(cur) != size):
        raise Stop('%s の形が想定と違います: %r' % (name, cur))
    lst = list(cur) if cur else [''] * size
    lst[-1] = ';'.join(sorted(set([k for k in lst[-1].split(';') if k] + KEYS)))
    if flow is not None:
        lst[0] = ';'.join(sorted(set([k for k in lst[0].split(';') if k] + [FLOW])))
    if cur is not None:
        text, n = re.subn(r'("%s"\s*:\s*)\[[^\]]*\]' % name, lambda m: m.group(1) + jstr(lst), text)
        if n != 1:
            raise Stop('%s を書き換えられません' % name)
    else:
        i = text.rindex('}')
        text = text[:i].rstrip() + ',\n    "%s": %s\n' % (name, jstr(lst)) + text[i:]

    # 意図した項目だけが変わったことを確かめる
    got = json.loads(text)
    allowed = set(KEYS) | {name} | ({'curr_bed_type'} if bed else set()) | ({FLOW} if flow is not None else set())
    changed = {k for k in set(d) | set(got) if d.get(k) != got.get(k)}
    if changed - allowed or got[KEYS[1]] != new_start or got[KEYS[0]] != new_end:
        raise Stop('想定外の項目が変わるため中止しました: %s' % sorted(changed - allowed))
    print('機種: %s / プレート: %s' % (got.get('printer_model'), got.get('curr_bed_type')))
    print('\n'.join('  ' + l for l in log))
    if flow is not None:
        print('  1層目の流量比: %s -> %s' % (d[FLOW], got[FLOW]))
    return text


def check(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            items = [(n, z.read(n).decode('utf-8', 'replace')) for n in z.namelist() if n.endswith('.gcode')]
    else:
        with open(path, encoding='utf-8', errors='replace') as f:
            items = [(os.path.basename(path), f.read())]
    if not items:
        raise Stop('G-code が入っていません。スライスしてから書き出したファイルを渡してください')
    for name, t in items:
        print('==', name)
        for k in ('printer_model', 'curr_bed_type', FLOW):
            m = re.search(r'^; %s = (.*)$' % k, t, re.M)
            print('  %s: %s' % (k, m.group(1).strip() if m else '不明'))
        trims = re.findall(r'^\s*(G29\.1\s[^;\n]*)', t, re.M)
        print('  G29.1(実行順):', ' / '.join(x.strip() for x in trims) or 'なし')


def main():
    ap = argparse.ArgumentParser(description='3MF の Z 補正を純正値から上げる')
    ap.add_argument('src')
    ap.add_argument('dst', nargs='?')
    ap.add_argument('--raise', dest='up', type=float, help='純正値からの上げ幅(mm)')
    ap.add_argument('--first-layer-flow', dest='flow', type=float,
                    help='1層目の流量比(純正は 1。%s 以上 1 未満)。省くと変えない' % MIN_FLOW)
    ap.add_argument('--bed', help='実際に載せるプレートの種類(例: "Textured PEI Plate")')
    ap.add_argument('--dry-run', action='store_true', help='保存せずに変更内容だけ表示する')
    ap.add_argument('--check', action='store_true', help='スライス済みファイルの補正値を表示する')
    a = ap.parse_args()
    if a.check:
        return check(a.src)
    if a.up is None or not 0 < a.up <= MAX_RAISE:
        ap.error('--raise は 0 より大きく %s 以下で指定してください' % MAX_RAISE)
    if a.flow is not None and not MIN_FLOW <= a.flow < 1:
        ap.error('--first-layer-flow は %s 以上 1 未満で指定してください' % MIN_FLOW)
    if not a.dst and not a.dry_run:
        ap.error('出力先を指定してください')
    if a.dst and os.path.exists(a.dst):
        ap.error('出力先が既にあります: ' + a.dst)
    with zipfile.ZipFile(a.src) as zi:
        if CONFIG not in zi.namelist():
            raise Stop('%s がありません。Bambu Studio で保存し直した 3MF を使ってください' % CONFIG)
        if any(n.endswith('.gcode') for n in zi.namelist()):
            raise Stop('スライス済みの G-code が入っています。スライス前のプロジェクトを使ってください')
        new = patch(zi.read(CONFIG).decode('utf-8'), a.up, a.bed, a.flow).encode('utf-8')
        if a.dry_run:
            print('(--dry-run のため保存していません)')
            return None
        with zipfile.ZipFile(a.dst, 'x', zipfile.ZIP_DEFLATED) as zo:
            for n in zi.infolist():
                zo.writestr(n, new if n.filename == CONFIG else zi.read(n))
    print('保存:', a.dst)


if __name__ == '__main__':
    try:
        main()
    except Stop as e:
        print('止めました:', e)
        sys.exit(3)
    except (OSError, zipfile.BadZipFile, ValueError) as e:
        print('エラー:', e, file=sys.stderr)
        sys.exit(2)
