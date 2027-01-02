#!/usr/bin/env python3
"""絵1枚から、NFCシールを中に入れられる多色プレートの 3MF を作る。

  python3 make_plate.py 絵.png 出力.3mf --shape round --color "#7EC8E3" --nfc 0.5,0.8

断面（既定）
  z 0.0–1.0  本体
  z 1.0–1.2  NFC用の空間（直径 28mm、高さ 0.2mm）   ← この層を刷り終えた所で一時停止。シールを入れる
  z 1.2–2.0  ふた（ここまでが地。厚さ 2.0mm）
  z 2.0–2.6  絵の部分だけ 0.6mm 盛り上がる（白・黒・色の3色まで）

通信はしない。元の絵は書き換えない。出力先がすでにあれば止まる（--force で上書き）。
要るもの: numpy, opencv-python-headless, shapely, trimesh, mapbox-earcut, pillow
"""
import argparse, json, os, re, shutil, sys, uuid, zipfile
from xml.sax.saxutils import escape

import cv2
import numpy as np
import trimesh
from PIL import Image
from shapely.affinity import scale as sscale, translate
from shapely.geometry import Point, Polygon, box
from shapely.ops import nearest_points, unary_union

W_, K_, C_ = 0, 1, 2
NAMES = {W_: "white", K_: "black", C_: "color"}
PRINTERS = {
    "A1": dict(machine="Bambu Lab A1 0.4 nozzle", process="0.20mm Standard @BBL A1", filament="Bambu PLA Basic @BBL A1", bed=256.0),
    "A1 mini": dict(machine="Bambu Lab A1 mini 0.4 nozzle", process="0.20mm Standard @BBL A1M", filament="Bambu PLA Basic @BBL A1M", bed=180.0),
}
STUDIO = [
    "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio",
    r"C:\Program Files\Bambu Studio\bambu-studio.exe",
    "/usr/bin/bambu-studio",
]


def args_():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image"); ap.add_argument("out")
    ap.add_argument("--shape", choices=["circle", "round", "square", "outline"], default="round", help="板の形。outline は絵の輪郭どおり")
    ap.add_argument("--hole", default="none", help="ひも穴: none / top / top-right / 絵の中の割合 X,Y")
    ap.add_argument("--color", default="#9A9A9A", help="3色目の色（白・黒に足す1色）")
    ap.add_argument("--nfc", default="0.5,0.5", help="NFC の空間の中心。絵の中の割合 X,Y（左上が 0,0）")
    ap.add_argument("--base", choices=["white", "color", "black"], default="white", help="板の本体の色")
    ap.add_argument("--field", choices=["all", "border"], default="all", help="盛り上げない範囲: all=本体色の所ぜんぶ / border=絵の外側の本体色だけ")
    ap.add_argument("--bleed", action="store_true", help="絵を板いっぱいに敷く（余白なし。square / round 用）")
    ap.add_argument("--two-color", action="store_true", help="白と黒の2色だけで作る（色のついた所も明るさで白か黒に分ける）")
    ap.add_argument("--single", action="store_true", help="1色で作る（黒の線 0.8mm、ほかの絵 0.4mm の2段）")
    ap.add_argument("--long", type=float, default=100.0, help="長辺 mm")
    ap.add_argument("--margin", type=float, default=3.0, help="絵のまわりの余白 mm")
    ap.add_argument("--thickness", type=float, default=2.0, help="地の厚さ mm")
    ap.add_argument("--relief", type=float, default=0.6, help="絵の盛り上げ mm")
    ap.add_argument("--pocket", type=float, default=28.0, help="NFC の空間の直径 mm（直径25mmのシールで 28）")
    ap.add_argument("--pocket-height", type=float, default=0.2)
    ap.add_argument("--pocket-z", type=float, default=1.0, help="空間の底の高さ mm")
    ap.add_argument("--wall", type=float, default=1.5, help="空間と板の縁の間に残す壁 mm")
    ap.add_argument("--black-lum", type=int, default=140, help="これより暗い所を黒にする（0-255）")
    ap.add_argument("--sat", type=int, default=45, help="これより鮮やかな所を3色目にする（RGB の最大-最小）")
    ap.add_argument("--midtone-color", type=int, default=0, help="1以上なら、この明るさより暗い無彩色（灰）も3色目にする（例 236）")
    ap.add_argument("--line-grow", type=float, default=0.06, help="黒い線を片側これだけ太らせる mm")
    ap.add_argument("--printer", choices=list(PRINTERS) + ["none"], default="A1", help="none なら機種の設定を入れない")
    ap.add_argument("--preview", help="確認図の PNG（省くと 出力名.png）")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.pocket_z + a.pocket_height + 0.4 > a.thickness + 1e-9: ap.error("空間の上のふたが 0.4mm より薄くなる")
    if a.pocket_z < 0.4: ap.error("空間の下の本体が 0.4mm より薄くなる")
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", a.color): ap.error("--color は #RRGGBB")
    return a


def classify(rgb, a):
    rgb = rgb.astype(np.int16)
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    sat = rgb.max(-1) - rgb.min(-1)
    if a.two_color: sat = np.zeros_like(sat)
    L = np.full(lum.shape, W_, np.uint8)
    if a.midtone_color: L[lum < a.midtone_color] = C_
    L[lum < a.black_lum] = K_
    L[(sat > a.sat) & (lum > 60)] = C_
    return cv2.medianBlur(L, 5)


def rounded_rect(w, h, r):
    return box(r, r, w - r, h - r).buffer(r, resolution=24)


def extrude(poly, h, z):
    ms = []
    for p in getattr(poly, "geoms", [poly]):
        if p.geom_type != "Polygon" or p.area < 1e-4: continue
        m = trimesh.creation.extrude_polygon(p, h); m.apply_translation([0, 0, z]); ms.append(m)
    return trimesh.util.concatenate(ms) if ms else None


def write_3mf(parts, path, title, center, pause_z):
    """parts: [{name, mesh, extruder}]。Bambu Studio が部品ごとの色つきで開ける形で書く。"""
    rid = len(parts) + 1; u = lambda: str(uuid.uuid4()); title = escape(title, {'"': "&quot;"})
    NS = ('xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" '
          'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p"')
    obj = ['<?xml version="1.0" encoding="UTF-8"?>', f'<model unit="millimeter" xml:lang="en-US" {NS}>', ' <metadata name="BambuStudio:3mfVersion">1</metadata>', ' <resources>']
    comp, cfg = [], []
    for i, p in enumerate(parts, 1):
        m = p["mesh"].copy(); c = (m.bounds[0] + m.bounds[1]) / 2; m.apply_translation(-c); pu = u()
        obj.append(f'  <object id="{i}" p:UUID="{pu}" type="model"><mesh><vertices>')
        obj += [f'<vertex x="{v[0]:.5f}" y="{v[1]:.5f}" z="{v[2]:.5f}"/>' for v in m.vertices]
        obj.append('</vertices><triangles>')
        obj += [f'<triangle v1="{f[0]}" v2="{f[1]}" v3="{f[2]}"/>' for f in m.faces]
        obj.append('</triangles></mesh></object>')
        comp.append(f'    <component p:path="/3D/Objects/object_1.model" objectid="{i}" p:UUID="{pu}" transform="1 0 0 0 1 0 0 0 1 {c[0]:.5f} {c[1]:.5f} {c[2]:.5f}"/>')
        cfg += [f'    <part id="{i}" subtype="normal_part">', f'      <metadata key="name" value="{p["name"]}"/>',
                f'      <metadata key="matrix" value="1 0 0 {c[0]:.5f} 0 1 0 {c[1]:.5f} 0 0 1 {c[2]:.5f} 0 0 0 1"/>',
                f'      <metadata key="source_file" value="{title}.3mf"/>', '      <metadata key="source_object_id" value="0"/>',
                f'      <metadata key="source_volume_id" value="{i - 1}"/>', f'      <metadata key="source_offset_x" value="{c[0]:.5f}"/>',
                f'      <metadata key="source_offset_y" value="{c[1]:.5f}"/>', f'      <metadata key="source_offset_z" value="{c[2]:.5f}"/>',
                f'      <metadata key="extruder" value="{p["extruder"]}"/>',
                f'      <mesh_stat face_count="{len(m.faces)}" edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>', '    </part>']
    obj += [' </resources>', '</model>']
    tf = f'transform="1 0 0 0 1 0 0 0 1 {center[0]:.4f} {center[1]:.4f} 0"'
    main = ['<?xml version="1.0" encoding="UTF-8"?>', f'<model unit="millimeter" xml:lang="en-US" {NS}>',
            ' <metadata name="Application">BambuStudio-02.00.00.00</metadata>', ' <metadata name="BambuStudio:3mfVersion">1</metadata>',
            f' <metadata name="Title">{title}</metadata>', ' <resources>', f'  <object id="{rid}" p:UUID="{u()}" type="model">', '   <components>',
            *comp, '   </components>', '  </object>', ' </resources>', f' <build p:UUID="{u()}">',
            f'  <item objectid="{rid}" p:UUID="{u()}" {tf} printable="1"/>', ' </build>', '</model>']
    ms = ['<?xml version="1.0" encoding="UTF-8"?>', '<config>', f'  <object id="{rid}">', f'    <metadata key="name" value="{title}"/>',
          '    <metadata key="extruder" value="1"/>', f'    <metadata face_count="{sum(len(p["mesh"].faces) for p in parts)}"/>', *cfg, '  </object>', '  <plate>', '    <metadata key="plater_id" value="1"/>',
          '    <metadata key="plater_name" value=""/>', '    <metadata key="locked" value="false"/>', '    <model_instance>',
          f'      <metadata key="object_id" value="{rid}"/>', '      <metadata key="instance_id" value="0"/>',
          '      <metadata key="identify_id" value="98"/>', '    </model_instance>', '  </plate>', '  <assemble>',
          f'   <assemble_item object_id="{rid}" instance_id="0" {tf} offset="0 0 0" />', '  </assemble>', '</config>']
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n <Default Extension="png" ContentType="image/png"/>\n <Default Extension="gcode" ContentType="text/x.gcode"/>\n <Default Extension="xml" ContentType="application/xml"/>\n <Default Extension="config" ContentType="application/xml"/>\n</Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n</Relationships>')
        z.writestr("3D/_rels/3dmodel.model.rels", '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n <Relationship Target="/3D/Objects/object_1.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n</Relationships>')
        z.writestr("3D/3dmodel.model", "\n".join(main)); z.writestr("3D/Objects/object_1.model", "\n".join(obj))
        z.writestr("Metadata/model_settings.config", "\n".join(ms)); z.writestr("Metadata/custom_gcode_per_layer.xml", pause_xml(pause_z))
        z.writestr("Metadata/slice_info.config", '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n  <header>\n    <header_item key="X-BBL-Client-Type" value="slicer"/>\n    <header_item key="X-BBL-Client-Version" value="02.00.00.00"/>\n  </header>\n</config>')


def pause_xml(z):
    """Bambu Studio の一時停止は「その層を刷る前」に入る。空間の層を刷り終えてから止めるため、空間の上面より1層（0.2mm）上を指定する。"""
    z = z + 0.2
    return ('<?xml version="1.0" encoding="utf-8"?>\n<custom_gcodes_per_layer>\n<plate>\n<plate_info id="1"/>\n'
            f'<layer top_z="{z:g}" type="1" extruder="1" color="" extra="" gcode="M400 U1"/>\n<mode value="MultiAsSingle"/>\n</plate>\n</custom_gcodes_per_layer>')


META = {"inherits", "include", "name", "type", "from", "setting_id", "instantiation", "filament_id", "description"}


def resolve(prof, kind, name):
    """純正プロファイルを、inherits と include をたどって1つにまとめる。"""
    path = os.path.join(prof, kind, name + ".json")
    if not os.path.exists(path):
        for f in os.listdir(os.path.join(prof, kind)):
            if f.endswith(".json"):
                try:
                    if json.load(open(os.path.join(prof, kind, f), encoding="utf-8")).get("name") == name: path = os.path.join(prof, kind, f); break
                except Exception: pass
    d = json.load(open(path, encoding="utf-8"))
    out = resolve(prof, kind, d["inherits"]) if d.get("inherits") else {}
    for inc in d.get("include", []): out.update(resolve(prof, kind, inc))
    if d.get("filament_id"): out["filament_id"] = d["filament_id"]
    out.update({k: v for k, v in d.items() if k not in META})
    return out


def bake_settings(path, printer, colours, pause_z):
    """Bambu Studio 付属の純正プロファイルを 3MF に入れる。入れないと、開いた側の設定次第で1色に見える。"""
    exe = next((p for p in STUDIO if os.path.exists(p)), None) or shutil.which("bambu-studio")
    if not exe: return "Bambu Studio が見つからないので、機種の設定は入れていない（開いてからフィラメントを足す）"
    prof = os.path.join(os.path.dirname(os.path.dirname(exe)), "Resources", "profiles", "BBL")
    if not os.path.isdir(prof): prof = os.path.join(os.path.dirname(exe), "resources", "profiles", "BBL")
    c = PRINTERS[printer]; n = max(len(colours), 1)
    try:
        mc, pr, fl = resolve(prof, "machine", c["machine"]), resolve(prof, "process", c["process"]), resolve(prof, "filament", c["filament"])
    except (OSError, KeyError, ValueError) as e:
        return f"純正プロファイルを読めないので、機種の設定は入れていない（{e}）"
    ps = {}
    ps.update(pr); ps.update(mc)
    for k, v in fl.items():
        if k in ("compatible_printers", "compatible_printers_condition", "compatible_prints", "compatible_prints_condition"): continue
        if k == "filament_id": continue
        ps[k] = v * n if isinstance(v, list) and len(v) == 1 else v
    ps.pop("compatible_printers", None); ps.pop("compatible_printers_condition", None)
    ps.update({"from": "project", "name": "project_settings", "version": "02.00.00.00", "printer_settings_id": c["machine"],
               "print_settings_id": c["process"], "filament_settings_id": [c["filament"]] * n, "filament_colour": colours,
               "curr_bed_type": "Textured PEI Plate", "print_compatible_printers": [c["machine"]],
               "flush_volumes_matrix": [("0" if i == j else "300") for i in range(n) for j in range(n)], "flush_volumes_vector": ["140"] * (2 * n),
               "enable_prime_tower": "1" if n > 1 else "0", "wipe_tower_x": ["15"], "wipe_tower_y": [f"{c['bed'] - 38:g}"],
               "filament_map": ["1"] * n, "filament_ids": [fl.get("filament_id", "GFA00")] * n})
    with zipfile.ZipFile(path) as z: files = {k: z.read(k) for k in z.namelist()}
    files["Metadata/project_settings.config"] = json.dumps(ps, indent=4, ensure_ascii=False).encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for k, d in files.items(): z.writestr(k, d)
    return f"機種の設定: {c['machine']} / {c['process']} / {c['filament']}（Bambu Studio 付属の純正プロファイルから）"


def main():
    a = args_()
    if os.path.exists(a.out) and not a.force: sys.exit(f"出力先がすでにある: {a.out}（--force で上書き）")
    try:
        im0 = Image.open(a.image)
    except Exception as e:
        sys.exit(f"絵として開けない: {a.image}（{e}）")
    if max(im0.size) > 8000: sys.exit(f"絵が大きすぎる（{im0.size[0]}x{im0.size[1]}）。長辺 8000px 以下に縮めてから渡す")
    img = np.asarray(im0.convert("RGB"))
    up = 3 if max(img.shape[:2]) < 1400 else 2
    img = cv2.resize(img, None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC)
    L = classify(img, a); H, Wd = L.shape
    base = {"white": W_, "color": C_, "black": K_}[a.base]
    if a.field == "all": flat = L == base
    else:
        _, lab = cv2.connectedComponents((L == base).astype(np.uint8), connectivity=4)
        edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
        flat = np.isin(lab, edge[edge > 0])
    art = ~flat
    if not art.any(): sys.exit("絵が見つからない（全部が本体の色になった）。--base や --black-lum を見直す")
    if a.shape == "outline":      # 板は絵のいちばん大きいかたまりの輪郭。離れた小さな部品は板の外になるので落とす
        cs, _ = cv2.findContours(art.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        sil = np.zeros(L.shape, np.uint8); cv2.drawContours(sil, [max(cs, key=cv2.contourArea)], -1, 1, -1)
        dropped = len(cs) - 1; art = art & (sil > 0)
    ys, xs = np.nonzero(art)
    bx0, bx1, by0, by1 = (0, Wd, 0, H) if a.bleed else (xs.min(), xs.max() + 1, ys.min(), ys.max() + 1)
    bw, bh = bx1 - bx0, by1 - by0
    m = 0.0 if a.bleed else a.margin
    hole = a.hole; LONG = a.long
    min_short = a.pocket + 2 * a.wall + 4
    if a.shape == "circle":
        cs, _ = cv2.findContours(art.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        (ccx, ccy), rr = cv2.minEnclosingCircle(np.concatenate(cs).astype(np.float32))
        top = 5.0 if hole == "top" else 0.0
        s = (LONG / 2 - m - top) / rr; PW = PH = LONG
        plate = Point(LONG / 2, LONG / 2).buffer(LONG / 2, resolution=128)
        ox, oy = LONG / 2 - ccx * s, LONG / 2 - top + ccy * s
    elif a.shape == "outline":
        s = LONG / max(bw, bh); PW, PH = bw * s, bh * s; ox, oy = -bx0 * s, PH + by0 * s; plate = None
    else:
        top = 8.0 if (hole == "top" and not a.bleed) else 0.0
        s = (LONG - 2 * m - top) / bh if bh >= bw else (LONG - 2 * m) / bw
        PW, PH = bw * s + 2 * m, bh * s + 2 * m + top
        PW, PH = (max(PW, min_short), PH) if PH >= PW else (PW, max(PH, min_short))
        plate = rounded_rect(PW, PH, 4.0 if a.shape == "round" else 0.6)
        ox, oy = (PW - bw * s) / 2 - bx0 * s, (PH - top + bh * s) / 2 + by0 * s
    to_mm = lambda p: translate(sscale(p, s, -s, origin=(0, 0)), ox, oy)

    def poly(mask):
        cs, hier = cv2.findContours(mask.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        out = []
        if hier is None: return Polygon()
        for i, c in enumerate(cs):
            if hier[0][i][3] != -1 or len(c) < 4: continue
            holes = []; j = hier[0][i][2]
            while j != -1:
                if len(cs[j]) >= 4: holes.append(cs[j][:, 0, :])
                j = hier[0][j][0]
            p = Polygon(c[:, 0, :], holes).buffer(0)
            if p.area > 0: out.append(p)
        return to_mm(unary_union(out)).simplify(0.02)

    kpx = max(1, int(round(a.line_grow / s)))
    Km = cv2.dilate((L == K_).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * kpx + 1, 2 * kpx + 1))).astype(bool) & (art | (L == K_))
    if a.shape == "outline": Km &= sil > 0
    if a.shape == "outline":
        plate = poly(sil).buffer(0.15).buffer(-0.15)
        if dropped: print(f"注意: 輪郭から離れた部品 {dropped} 個は板の外になるので落とした")
    opened = lambda p, d: p.buffer(-d).buffer(d)
    P = {K_: opened(poly(Km & art), 0.08).intersection(plate) if base != K_ else opened(poly((L == K_) & art), 0.08).intersection(plate)}
    P[C_] = opened(poly((L == C_) & ~Km & art), 0.1).intersection(plate).difference(P[K_])
    P[W_] = opened(poly((L == W_) & ~Km & art), 0.1).intersection(plate).difference(unary_union([P[K_], P[C_]]))
    hp = None
    if hole == "top": hp = Point(PW / 2, PH - 6.0)
    elif hole == "top-right": hp = Point(PW - 6.0, PH - 6.0)
    elif hole != "none":
        hx, hy = map(float, hole.split(",")); hp = to_mm(Point(hx * Wd, hy * H))
    if hp is not None:
        hp = hp.buffer(2.0, resolution=48)
        if not plate.buffer(-1.0).contains(hp): sys.exit("ひも穴が板からはみ出す。--hole を X,Y（絵の中の割合）で板の内側に指定する")
        plate = plate.difference(hp)
        P = {k: v.difference(hp.buffer(0.6)) for k, v in P.items()}
    nx, ny = map(float, a.nfc.split(","))
    want = to_mm(Point(nx * Wd, ny * H))
    allowed = plate.buffer(-(a.pocket / 2 + a.wall))
    if allowed.is_empty: sys.exit(f"NFC の空間（直径 {a.pocket}mm）が板に入らない。--long を大きくするか --pocket を小さくする")
    ctr = want if allowed.contains(want) else nearest_points(allowed, want)[0]
    cavity = ctr.buffer(a.pocket / 2, resolution=96)
    if hp is not None and cavity.distance(hp) < 1.0: sys.exit("ひも穴が NFC の空間に重なる。--hole か --nfc を変える")

    z1, z2, z3 = a.pocket_z, a.pocket_z + a.pocket_height, a.thickness
    hts = {K_: 0.8, C_: 0.4, W_: 0.4} if a.single else {k: a.relief for k in P}
    body = [extrude(plate, z1, 0), extrude(plate.difference(cavity), a.pocket_height, z1), extrude(plate, z3 - z2, z2)]
    hexes = {W_: "#FFFFFF", K_: "#000000", C_: a.color.upper()}
    ext = {base: 1}; parts = []
    if a.single:
        body += [extrude(P[k], hts[k], z3) for k in P]
    else:
        body.append(extrude(P[base], hts[base], z3))
        for k in (K_, C_, W_):
            if k != base and P[k].area > 0.05: ext[k] = len(ext) + 1
    parts.append({"name": "body_" + NAMES[base], "mesh": trimesh.util.concatenate([b for b in body if b is not None]), "extruder": 1})
    if not a.single:
        for k, e in ext.items():
            if k != base: parts.append({"name": "art_" + NAMES[k], "mesh": extrude(P[k], hts[k], z3), "extruder": e})
    bed = PRINTERS[a.printer]["bed"] if a.printer != "none" else 180.0
    write_3mf(parts, a.out, os.path.splitext(os.path.basename(a.out))[0], (bed / 2 - PW / 2, bed / 2 - PH / 2), z2)
    colours = [hexes[k] for k, _ in sorted(ext.items(), key=lambda kv: kv[1])]
    note = bake_settings(a.out, a.printer, colours, z2) if a.printer != "none" else "機種の設定は入れていない"

    # 確認図（上から見た絵。赤い点線が NFC の空間）
    sc = 8.0; pad = 3.0
    cv = np.full((int((PH + 2 * pad) * sc), int((PW + 2 * pad) * sc), 3), (122, 107, 93), np.uint8)
    def fill(g, hx, dark=1.0):
        col = tuple(int(int(hx[i:i + 2], 16) * dark) for i in (1, 3, 5))
        for p in getattr(g, "geoms", [g]):
            if p.geom_type != "Polygon" or p.is_empty: continue
            rings = [np.round((np.asarray(r.coords) + pad) * [sc, -sc] + [0, cv.shape[0]]).astype(np.int32) for r in [p.exterior, *p.interiors]]
            cv2.fillPoly(cv, rings, col, lineType=cv2.LINE_AA)
    fill(plate, hexes[base], 0.86)
    for k in (W_, C_, K_): fill(P[k], hexes[base] if a.single else hexes[k], 0.7 if (a.single and k == K_) else (0.8 if a.single else 1.0))
    ring = np.round((np.asarray(cavity.exterior.coords) + pad) * [sc, -sc] + [0, cv.shape[0]]).astype(np.int32)
    for i in range(0, len(ring) - 4, 8): cv2.polylines(cv, [ring[i:i + 4]], False, (255, 0, 0), 2, cv2.LINE_AA)
    pv = a.preview or os.path.splitext(a.out)[0] + ".png"; Image.fromarray(cv).save(pv)

    vol = sum(float(p["mesh"].volume) for p in parts)
    exp = plate.area * z3 - cavity.area * a.pocket_height + sum(P[k].area * hts[k] for k in P)
    print(f"保存: {a.out}\n確認図: {pv}")
    print(f"板: {PW:.1f} x {PH:.1f} mm、地 {z3:g}mm、いちばん高い所 {z3 + max(hts.values()):g}mm")
    print(f"フィラメント: " + ", ".join(f"{e}={NAMES[k]}({hexes[k]})" for k, e in sorted(ext.items(), key=lambda kv: kv[1])))
    print(f"絵の面積 mm2: 白 {P[W_].area:.0f} / 黒 {P[K_].area:.0f} / 色 {P[C_].area:.0f}")
    print(f"NFC の空間: 直径 {a.pocket:g}mm、高さ {z1:g}〜{z2:g}mm、{z2:g}mm まで刷った所で一時停止、縁までの壁 {plate.exterior.distance(cavity):.2f}mm"
          + (f"、希望の位置から {want.distance(ctr):.1f}mm 内へ寄せた" if want.distance(ctr) > 0.05 else ""))
    print(f"体積の検算: {vol:.1f} / {exp:.1f} mm3" + ("" if abs(vol - exp) < max(5.0, exp * 0.002) else "  ← ずれている。形が壊れていないか確認図を見る"))
    print(note)


if __name__ == "__main__":
    main()
