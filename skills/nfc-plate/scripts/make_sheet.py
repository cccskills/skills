#!/usr/bin/env python3
"""確認図（make_plate.py が出す PNG）を、ファイル名つきの一覧1枚にまとめる。印刷するファイルを取り違えないために使う。

  python3 make_sheet.py 出力.png 確認図1.png 確認図2.png ... [--labels labels.tsv] [--title "見出し"]

labels.tsv は「ファイル名（拡張子なし）<TAB>添える言葉」を1行ずつ。通信はしない。要るもの: pillow
"""
import argparse, os, sys
from PIL import Image, ImageDraw, ImageFont

FONTS = ["/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc", "C:/Windows/Fonts/meiryob.ttc",
         "C:/Windows/Fonts/YuGothB.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc"]

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("out"); ap.add_argument("images", nargs="+")
ap.add_argument("--labels"); ap.add_argument("--title", default=""); ap.add_argument("--cols", type=int, default=5)
a = ap.parse_args()
fp = next((f for f in FONTS if os.path.exists(f)), None)
font = (lambda n: ImageFont.truetype(fp, n)) if fp else (lambda n: ImageFont.load_default())
if not fp: print("日本語のフォントが見つからない。添える言葉が日本語だと文字が化ける", file=sys.stderr)
labels = {}
if a.labels:
    for line in open(a.labels, encoding="utf-8"):
        if "\t" in line: k, v = line.rstrip("\n").split("\t", 1); labels[k] = v
CW, CH, HD = 520, 470, 84
top = 70 if a.title else 0
rows = (len(a.images) + a.cols - 1) // a.cols
sheet = Image.new("RGB", (CW * min(a.cols, len(a.images)), top + (CH + HD) * rows), "#f4f4f4"); d = ImageDraw.Draw(sheet)
if a.title: d.text((16, 18), a.title, font=font(26), fill="#222")
for i, f in enumerate(a.images):
    name = os.path.splitext(os.path.basename(f))[0]; x = (i % a.cols) * CW; y = top + (i // a.cols) * (CH + HD)
    d.rectangle([x + 4, y + 4, x + CW - 4, y + CH + HD - 4], fill="white", outline="#bbb")
    size = 30
    while size > 14 and d.textlength(name, font=font(size)) > CW - 32: size -= 2      # 長い名前は枠に収まるまで小さくする
    d.text((x + 16, y + 12), name, font=font(size), fill="#000"); d.text((x + 16, y + 48), labels.get(name, ""), font=font(24), fill="#555")
    im = Image.open(f).convert("RGB"); im.thumbnail((CW - 24, CH - 16)); sheet.paste(im, (x + (CW - im.width) // 2, y + HD + (CH - 8 - im.height) // 2))
sheet.save(a.out); print("保存:", a.out, sheet.size)
