#!/usr/bin/env python3
"""Valida los GLB, meta.json e integracion de la Catedral de Oaxaca.

Comprueba (imprime OK/FAIL y termina con RESULT PASS o RESULT FAIL):
  - contrato glTF: lod0 y lod1 con nodo identidad, POSITION float32, NORMAL int8
    unitario, TEXCOORD_0 uint8 normalizado, _PANEL uint8 entero sin normalizar,
    primitivas indexadas, texturas PNG embebidas 256x256 con REPEAT
  - peso: lod0 < 110 KB y lod1 < 250 KB
  - base y=0, altura estimada (no medida) 25.7 m en meta.json e igual en lod0 y lod1; mismo eje/centro
    (cotas XZ identicas entre LOD)
  - planta dentro de la huella OSM way 121991412 (holgura 3 cm) y acotada por ella
  - giro heading_deg calculado con los lados de la huella en marco MapLibre y
    verificado contra el edificio 173079 de public/data/city.pmtiles
    (error de giro < 1 grado, de centro y esquinas < 1 m)
  - meta.json, public/landmarks/index.json y ciudad.json coherentes; hide_ids =
    edificios de city.pmtiles con centroide dentro de la huella ([173079])
  - atlas procedural: cantera verde grisacea mas oscura que la portada clara,
    zocalo con sombra de contacto, puerta oscura y relieves cantera calida (no rosa)
  - altura 25.7 m declarada estimada desde foto frontal escalada a 34.8 m OSM;
    maximo INEGI dentro de la huella 20.27 m

Uso:
  python3 geometry/validar_catedral.py
"""
from __future__ import annotations

import gzip
import io
import json
import math
import struct
import sys
from pathlib import Path

import mapbox_vector_tile
import numpy as np
from PIL import Image
from pmtiles.reader import MmapSource, Reader
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
LANDMARK_DIR = ROOT / "public" / "landmarks" / "catedral"
INDEX_PATH = ROOT / "public" / "landmarks" / "index.json"
CIUDAD_PATH = ROOT / "ciudad.json"
OSM_PATH = ROOT / "pipeline" / "source" / "osm_lugares.json"
PMTILES = ROOT / "public" / "data" / "city.pmtiles"

CENTER = [-96.725026, 17.061542]
OSM_WAY_ID = 121991412
BUILDING_ID = 173079
SOUTH_BUILDING_ID = 173078
SIZE_LIMIT = {0: 110 * 1024, 1: 250 * 1024}
HEIGHT_M = 25.7
HEADING_DEG = 11.89
R_EARTH = 6378137.0
COMP_FMT = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
COMP_SIZE = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}

FAILS = []


def fail(msg):
    FAILS.append(msg)
    print("FAIL", msg)


def ok(msg):
    print("OK", msg)


def parse_glb(path):
    data = path.read_bytes()
    if data[:4] != b"glTF":
        raise ValueError(f"{path.name}: bad magic")
    version, length = struct.unpack_from("<II", data, 4)
    if version != 2 or length != len(data):
        raise ValueError(f"{path.name}: bad header")
    off = 12
    chunks = {}
    while off + 8 <= len(data):
        clen, ctype = struct.unpack_from("<I4s", data, off)
        off += 8
        chunks[ctype] = data[off:off + clen]
        off += clen
    gltf = json.loads(chunks[b"JSON"].rstrip().decode("utf-8"))
    blob = chunks[b"BIN\x00"]
    if gltf["buffers"][0]["byteLength"] > len(blob):
        raise ValueError(f"{path.name}: buffer too long")
    return gltf, blob, len(data)


def read_accessor(gltf, blob, index, normalized=True):
    acc = gltf["accessors"][index]
    view = gltf["bufferViews"][acc["bufferView"]]
    comp = acc["componentType"]
    width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    size = COMP_SIZE[comp]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = view.get("byteStride", size * width)
    fmt = COMP_FMT[comp]
    values = []
    for i in range(acc["count"]):
        row = struct.unpack_from("<" + fmt * width, blob, start + i * stride)
        if normalized and acc.get("normalized", False):
            if comp in (5120, 5122):
                div = 127.0 if comp == 5120 else 32767.0
                row = tuple(max(c / div, -1.0) for c in row)
            else:
                div = 255.0 if comp == 5121 else 65535.0
                if comp in (5121, 5123):
                    row = tuple(c / div for c in row)
        values.append(row if width > 1 else row[0])
    return acc, values


def lonlat_to_en(lon, lat, lon0, lat0):
    s = R_EARTH * math.cos(math.radians(lat0))
    mx, my = math.radians(lon), math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    mx0 = math.radians(lon0)
    my0 = math.log(math.tan(math.pi / 4 + math.radians(lat0) / 2))
    return s * (mx - mx0), s * (my - my0)


def deg2num(lon, lat, z):
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    lr = math.radians(lat)
    y = int((1.0 - math.log(math.tan(lr) + 1.0 / math.cos(lr)) / math.pi) / 2.0 * n)
    return x, y


def mrr_heading(poly):
    mrr = poly.minimum_rotated_rectangle
    rc = list(mrr.exterior.coords)[:-1]
    lens = [math.hypot(rc[(i + 1) % 4][0] - rc[i][0], rc[(i + 1) % 4][1] - rc[i][1]) for i in range(4)]
    i_long = max(range(4), key=lambda i: lens[i])
    dx = rc[(i_long + 1) % 4][0] - rc[i_long][0]
    dy = rc[(i_long + 1) % 4][1] - rc[i_long][1]
    if dx < 0:
        dx, dy = -dx, -dy
    L = math.hypot(dx, dy)
    ux, uy = dx / L, dy / L
    heading = math.degrees(math.atan2(-uy, ux))
    if heading < 0:
        heading += 360.0
    return heading, lens[i_long], min(lens), (ux, uy)


def read_pmtiles_buildings():
    """Lee los edificios de las teselas z16 alrededor de la Catedral (lon/lat)."""
    lon0, lat0 = CENTER
    out = []
    seen = set()
    with open(PMTILES, "rb") as fp:
        reader = Reader(MmapSource(fp))
        z = int(reader.metadata()["maxzoom"])
        tx0, ty0 = deg2num(lon0, lat0, z)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                raw = reader.get(z, tx0 + dx, ty0 + dy)
                if not raw:
                    continue
                if raw[:2] == b"\x1f\x8b":
                    raw = gzip.decompress(raw)
                layers = mapbox_vector_tile.decode(raw, default_options={"y_coord_down": True})
                ld = layers.get("buildings")
                if not ld:
                    continue
                ext = ld.get("extent", 4096)
                n = 2 ** z
                for feat in ld["features"]:
                    fid = feat.get("id")
                    geom = feat.get("geometry")
                    if fid is None or not geom:
                        continue

                    def conv(ring):
                        pts = []
                        for px, py in ring:
                            lon = (tx0 + dx + px / ext) / n * 360.0 - 180.0
                            lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (ty0 + dy + py / ext) / n))))
                            pts.append((lon, lat))
                        return pts

                    if geom["type"] == "Polygon":
                        polys = [Polygon(conv(geom["coordinates"][0]))]
                    elif geom["type"] == "MultiPolygon":
                        polys = [Polygon(conv(p[0])) for p in geom["coordinates"]]
                    else:
                        continue
                    polys = [p if p.is_valid else p.buffer(0) for p in polys]
                    polys = [p for p in polys if not p.is_empty]
                    if not polys:
                        continue
                    g = unary_union(polys)
                    key = (int(fid), round(g.centroid.x, 7), round(g.centroid.y, 7), round(g.area, 2))
                    if key in seen:
                        continue
                    seen.add(key)
                    out.append((int(fid), g, feat.get("properties", {})))
    return out


TILE_RECTS = {
    0: (1, 1, 254, 254), 1: (257, 1, 510, 254), 2: (1, 257, 62, 318),
    3: (129, 257, 190, 318), 4: (257, 257, 318, 318), 5: (129, 321, 254, 446),
    6: (65, 257, 126, 318), 7: (321, 257, 382, 318), 8: (257, 321, 318, 382),
    9: (385, 321, 446, 382), 10: (257, 385, 318, 446), 11: (385, 385, 414, 414),
    12: (321, 385, 382, 446), 13: (321, 321, 382, 382), 14: (1, 321, 126, 446),
    15: (385, 257, 446, 318), 16: (193, 257, 254, 318), 17: (449, 321, 510, 382),
    18: (449, 257, 510, 318),
}


def luma_rgb(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def check_texture(png_bytes, lod):
    im = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    w, h = im.size
    if w & (w - 1) or h & (h - 1):
        fail(f"lod{lod} textura no potencia de dos {w}x{h}")
    if (w, h) != (512, 512):
        fail(f"lod{lod} atlas {w}x{h} != 512x512")
    arr = np.asarray(im, dtype=np.float64)
    lum = 0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]

    def stats(rect):
        x0, y0, x1, y1 = rect
        reg = arr[y0:y1 + 1, x0:x1 + 1]
        l = lum[y0:y1 + 1, x0:x1 + 1]
        return reg.reshape(-1, 3).mean(axis=0), float(l.mean()), float(l.min()), float(l.max())

    st = {pid: stats(rect) for pid, rect in TILE_RECTS.items()}

    def lmean(rgb):
        return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]

    # Ningun pixel de textura por debajo de 60 (el campanario ya no es negro)
    for pid, (m, l, lo, hi) in st.items():
        if lo < 60.0:
            fail(f"lod{lod} panel {pid} con luminancia minima {lo:.1f} < 60")

    wm, wl, wlo, whi = st[0]
    lm, ll, _, _ = st[1]
    sm, sl, _, _ = st[2]
    dm, dl, _, _ = st[3]
    vm, vl, _, _ = st[4]
    rm, rl, rlo, rhi = st[5]
    bm, bl, blo, _ = st[7]
    em, el, elo, ehi = st[8]
    am, al, alo, _ = st[9]
    tm, tl, _, _ = st[10]
    imn, il, ilo, ili = st[11]
    shm, shl, _, _ = st[12]
    rlm, rll, _, _ = st[13]
    asm, asl, aslo, ashi = st[14]
    mm, ml, _, _ = st[15]
    cdm, cdl, _, _ = st[16]
    cpm, cpl, _, _ = st[17]
    bzm, bzl, _, _ = st[18]

    if not (190.0 <= wl <= 225.0 and wm[0] > wm[1] > wm[2] and (whi - wlo) >= 40.0):
        fail(f"lod{lod} cantera verde fuera de paleta mezclada: rgb={wm.round(1)} lum={wl:.1f} rango={whi-wlo:.0f}")
    if not (ll > wl + 4.0):
        fail(f"lod{lod} portada clara no mas clara que muros: {ll:.1f} vs {wl:.1f}")
    if not (sl > wl + 10.0 and sl > ll):
        fail(f"lod{lod} piedra labrada no clara: {sl:.1f} vs {wl:.1f}")
    if not (180.0 <= rl <= 220.0 and rm[0] > rm[1] > rm[2] and (rhi - rlo) <= 40.0):
        fail(f"lod{lod} techo no crema suave: rgb={rm.round(1)} lum={rl:.1f} rango={rhi-rlo:.0f}")
    if not (100.0 <= dl <= 155.0 and dm[0] > dm[1] + 25.0 and dm[1] > dm[2] + 5.0):
        fail(f"lod{lod} puerta roja no madera roja oscura: rgb={dm.round(1)} lum={dl:.1f}")
    if not (100.0 <= cdl <= 155.0 and cdm[0] > cdm[1] + 12.0 and cdm[1] > cdm[2] + 7.0):
        fail(f"lod{lod} puerta cafe fuera de tono: rgb={cdm.round(1)} lum={cdl:.1f}")
    if not (vl >= 120.0 and vm[2] > vm[0] + 8.0):
        fail(f"lod{lod} vano no vidrio gris azulado: rgb={vm.round(1)} lum={vl:.1f}")
    if not (110.0 <= bl <= 145.0 and bm[0] > bm[1] + 8.0 and bm[1] > bm[2] + 10.0):
        fail(f"lod{lod} campanario interior no cantera calida en sombra: rgb={bm.round(1)} lum={bl:.1f}")
    if not (125.0 <= el <= 165.0 and em[0] > em[1] + 14.0 and em[1] > em[2] + 14.0 and (ehi - elo) >= 60.0):
        fail(f"lod{lod} relieve_cantera no es cantera calida sin rosa: rgb={em.round(1)} lum={el:.1f}")
    if not (rll > el + 40.0 and rlm[0] > rlm[1] + 12.0 and rlm[1] > rlm[2] + 12.0):
        fail(f"lod{lod} relieve claro sin contraste con campo tallado: {rll:.1f} vs {el:.1f}")
    if not (130.0 <= asl <= 170.0 and asm[0] > asm[1] + 14.0 and asm[1] > asm[2] + 14.0 and (ashi - aslo) >= 60.0):
        fail(f"lod{lod} relieve_asuncion fuera de cantera o sin detalle: rgb={asm.round(1)} lum={asl:.1f} rango={ashi-aslo:.0f}")
    if not (al >= 150.0 and am[0] > am[2] + 20.0):
        fail(f"lod{lod} azulejo no ocre/gris rojizo: rgb={am.round(1)} lum={al:.1f}")
    if not (cpl >= 170.0 and cpm[2] > cpm[0] + 10.0):
        fail(f"lod{lod} cupulin no azul y blanco: rgb={cpm.round(1)} lum={cpl:.1f}")
    if not (tl >= 120.0 and tm[0] > tm[1] + 25.0 and tm[1] > tm[2] + 8.0):
        fail(f"lod{lod} teja no terracota: rgb={tm.round(1)} lum={tl:.1f}")
    if not (85.0 <= il <= 165.0 and ili - ilo < 20.0):
        fail(f"lod{lod} hierro fuera de rango: lum={il:.1f}")
    if not (110.0 <= shl <= 150.0 and shm[0] > shm[2] + 20.0):
        fail(f"lod{lod} sombra_piedra fuera de rango: rgb={shm.round(1)} lum={shl:.1f}")
    if not (ml >= 190.0 and mm[0] > mm[1] > mm[2]):
        fail(f"lod{lod} marco_labrado fuera de rango: rgb={mm.round(1)} lum={ml:.1f}")
    if not (130.0 <= bzl <= 200.0 and bzm[0] > bzm[1] + 15.0 and bzm[1] > bzm[2] + 20.0):
        fail(f"lod{lod} bronce fuera de rango: rgb={bzm.round(1)} lum={bzl:.1f}")
    zoc_top = lum[TILE_RECTS[6][1]:TILE_RECTS[6][1] + 8, TILE_RECTS[6][0]:TILE_RECTS[6][2] + 1].mean()
    zoc_bot = lum[TILE_RECTS[6][3] - 7:TILE_RECTS[6][3] + 1, TILE_RECTS[6][0]:TILE_RECTS[6][2] + 1].mean()
    if not (zoc_bot < zoc_top - 20.0):
        fail(f"lod{lod} zocalo sin sombra de contacto: {zoc_top:.0f} -> {zoc_bot:.0f}")
    ok(f"lod{lod} atlas {w}x{h} muros=({wm[0]:.0f},{wm[1]:.0f},{wm[2]:.0f}) lum={wl:.0f} "
       f"portada={ll:.0f} techo={rl:.0f} puerta_roja={dl:.0f} puerta_cafe={cdl:.0f} "
       f"vano={vl:.0f} campanario={bl:.0f} relieve={el:.0f} azulejo={al:.0f} cupulin={cpl:.0f} "
       f"min={min(st[p][2] for p in st):.0f}")
    return png_bytes


def check_glb(lod, meta):
    path = LANDMARK_DIR / f"lod{lod}.glb"
    if not path.is_file():
        fail(f"{path.name} missing")
        return None
    gltf, blob, nbytes = parse_glb(path)
    if nbytes >= SIZE_LIMIT[lod]:
        fail(f"lod{lod} peso {nbytes} >= {SIZE_LIMIT[lod]}")
    else:
        ok(f"lod{lod} peso {nbytes} < {SIZE_LIMIT[lod]} bytes")
    if gltf.get("extensionsUsed") or gltf.get("extensionsRequired"):
        fail(f"lod{lod} usa extensiones {gltf.get('extensionsUsed')}")
    node = gltf["nodes"][0]
    for key in ("matrix", "translation", "rotation", "scale"):
        if key in node:
            fail(f"lod{lod} nodo no es identidad: contiene {key}")
    if node.get("mesh") != 0 or len(gltf.get("nodes", [])) != 1:
        fail(f"lod{lod} nodo/malla inesperados")
    if gltf.get("scene") != 0 or gltf.get("scenes") != [{"nodes": [0]}]:
        fail(f"lod{lod} escena inesperada")
    ok(f"lod{lod} nodo identidad, sin transformaciones")
    # materiales y texturas
    mats = gltf.get("materials", [])
    imgs = gltf.get("images", [])
    texs = gltf.get("textures", [])
    samplers = gltf.get("samplers", [])
    if len(mats) != 1 or len(imgs) != 1 or len(texs) != 1 or len(samplers) != 1:
        fail(f"lod{lod} materiales/imagenes/texturas inesperados")
        return None
    pbr = mats[0].get("pbrMetallicRoughness", {})
    if pbr.get("baseColorTexture", {}).get("index") != 0:
        fail(f"lod{lod} material sin baseColorTexture")
    if pbr.get("metallicFactor", 1.0) > 0.01:
        fail(f"lod{lod} metallicFactor {pbr.get('metallicFactor')}")
    if samplers[0].get("wrapS") != 10497 or samplers[0].get("wrapT") != 10497:
        fail(f"lod{lod} sampler sin REPEAT")
    image = imgs[0]
    if "uri" in image or image.get("mimeType") != "image/png" or "bufferView" not in image:
        fail(f"lod{lod} imagen no embebida o mime incorrecto")
        return None
    view = gltf["bufferViews"][image["bufferView"]]
    png = blob[view.get("byteOffset", 0):view.get("byteOffset", 0) + view["byteLength"]]
    png = check_texture(png, lod)
    # atributos compartidos
    prims = gltf["meshes"][0]["primitives"]
    if not prims:
        fail(f"lod{lod} sin primitivas")
        return None
    attrs0 = prims[0]["attributes"]
    for name in ("POSITION", "NORMAL", "TEXCOORD_0", "COLOR_0", "_PANEL"):
        if name not in attrs0:
            fail(f"lod{lod} falta atributo {name}")
            return None
    pos_acc = gltf["accessors"][attrs0["POSITION"]]
    nrm_acc = gltf["accessors"][attrs0["NORMAL"]]
    uv_acc = gltf["accessors"][attrs0["TEXCOORD_0"]]
    col_acc = gltf["accessors"][attrs0["COLOR_0"]]
    pan_acc = gltf["accessors"][attrs0["_PANEL"]]
    if pos_acc.get("componentType") != 5126 or pos_acc.get("type") != "VEC3":
        fail(f"lod{lod} POSITION no es float32 VEC3")
    if nrm_acc.get("componentType") != 5120 or not nrm_acc.get("normalized") or nrm_acc.get("type") != "VEC3":
        fail(f"lod{lod} NORMAL no es int8 normalizado VEC3")
    if uv_acc.get("componentType") != 5121 or not uv_acc.get("normalized") or uv_acc.get("type") != "VEC2":
        fail(f"lod{lod} TEXCOORD_0 no es uint8 normalizado VEC2")
    if col_acc.get("componentType") != 5121 or not col_acc.get("normalized") or col_acc.get("type") != "VEC4":
        fail(f"lod{lod} COLOR_0 no es uint8 normalizado VEC4")
    if pan_acc.get("componentType") != 5121 or pan_acc.get("normalized", False) or pan_acc.get("type") != "SCALAR":
        fail(f"lod{lod} _PANEL no es uint8 entero sin normalizar")
    _, positions = read_accessor(gltf, blob, attrs0["POSITION"])
    _, normals = read_accessor(gltf, blob, attrs0["NORMAL"])
    _, uvs = read_accessor(gltf, blob, attrs0["TEXCOORD_0"])
    _, colors = read_accessor(gltf, blob, attrs0["COLOR_0"])
    _, pan_vals = read_accessor(gltf, blob, attrs0["_PANEL"], normalized=False)
    if not (len(positions) == len(normals) == len(uvs) == len(colors) == len(pan_vals)):
        fail(f"lod{lod} conteos de atributos distintos")
    cmin = min(min(float(c[0]), float(c[1]), float(c[2])) for c in colors)
    cmax = max(max(float(c[0]), float(c[1]), float(c[2])) for c in colors)
    if cmin < 0.55 or cmax > 1.001 or cmax - cmin < 0.05:
        fail(f"lod{lod} COLOR_0 fuera de rango o sin contraste: {cmin:.2f}..{cmax:.2f}")
    else:
        ok(f"lod{lod} COLOR_0 {len(colors)} colores, rango {cmin:.2f}..{cmax:.2f}")
    pos = np.array(positions, dtype=np.float64)
    if not np.isfinite(pos).all():
        fail(f"lod{lod} POSITION no finita")
    max_nerr = 0.0
    bad_norm = 0
    for n in normals:
        length = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
        max_nerr = max(max_nerr, abs(length - 1.0))
        if abs(length - 1.0) > 0.02:
            bad_norm += 1
    if bad_norm:
        fail(f"lod{lod} {bad_norm} normales no unitarias (error max {max_nerr:.4f})")
    else:
        ok(f"lod{lod} {len(normals)} normales unitarias (error max {max_nerr:.4f})")
    for u, v in uvs:
        if not (0.0 <= u <= 1.0 and 0.0 <= v <= 1.0):
            fail(f"lod{lod} UV fuera de rango {u},{v}")
            break
    for p in pan_vals:
        if int(p) != p or not (0 <= int(p) < len(meta["panels"])):
            fail(f"lod{lod} _PANEL invalido {p}")
            break
    # primitivas e indices
    panels_seen = {}
    tri_total = 0
    for prim in prims:
        at = prim.get("attributes", {})
        if at.get("POSITION") != attrs0["POSITION"] or at.get("NORMAL") != attrs0["NORMAL"] or \
                at.get("TEXCOORD_0") != attrs0["TEXCOORD_0"] or at.get("COLOR_0") != attrs0["COLOR_0"] or \
                at.get("_PANEL") != attrs0["_PANEL"]:
            fail(f"lod{lod} primitiva con atributos no compartidos")
        if prim.get("mode", 4) != 4 or "indices" not in prim or prim.get("material") != 0:
            fail(f"lod{lod} primitiva no indexada o material distinto")
            continue
        idx_acc, idx = read_accessor(gltf, blob, prim["indices"], normalized=False)
        if idx_acc.get("componentType") != 5123 or idx_acc.get("type") != "SCALAR":
            fail(f"lod{lod} indices no uint16 SCALAR")
        vals = [int(i) for i in idx]
        if vals and (min(vals) < 0 or max(vals) >= len(positions)):
            fail(f"lod{lod} indice fuera de rango")
        ids = {int(pan_vals[i]) for i in vals}
        if len(ids) != 1:
            fail(f"lod{lod} primitiva con varios _PANEL {ids}")
            continue
        pid = ids.pop()
        if str(pid) not in meta["panels"]:
            fail(f"lod{lod} panel {pid} no declarado en meta")
        if len(vals) % 3 != 0:
            fail(f"lod{lod} indices no multiplos de 3")
        panels_seen[pid] = panels_seen.get(pid, 0) + len(vals) // 3
        tri_total += len(vals) // 3
    expected = {int(k) for k in meta["panels"]}
    if set(panels_seen) != expected:
        fail(f"lod{lod} paneles vistos {sorted(panels_seen)} != {sorted(expected)}")
    else:
        ok(f"lod{lod} primitivas por panel {dict(sorted(panels_seen.items()))} tris={tri_total}")
    ymin, ymax = float(pos[:, 1].min()), float(pos[:, 1].max())
    xmin, xmax = float(pos[:, 0].min()), float(pos[:, 0].max())
    zmin, zmax = float(pos[:, 2].min()), float(pos[:, 2].max())
    if abs(ymin) > 1e-4:
        fail(f"lod{lod} base y={ymin} != 0")
    if abs(ymax - HEIGHT_M) > 1e-4:
        fail(f"lod{lod} altura {ymax} != {HEIGHT_M}")
    if abs(ymin) <= 1e-4 and abs(ymax - HEIGHT_M) <= 1e-4:
        ok(f"lod{lod} base y={ymin:.4f} altura y={ymax:.4f}")
    return {"pos": pos, "bounds": (xmin, xmax, ymin, ymax, zmin, zmax), "png": png,
            "tris": tri_total, "bytes": nbytes}


def main():
    if not (LANDMARK_DIR / "meta.json").is_file():
        fail("meta.json missing")
        print("RESULT FAIL")
        return 1
    meta = json.loads((LANDMARK_DIR / "meta.json").read_text(encoding="utf-8"))
    index = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    ciudad = json.loads(CIUDAD_PATH.read_text(encoding="utf-8"))
    # meta / index / ciudad
    required = ["version", "id", "name", "city_id", "center", "heading_deg", "height_m",
                "height_source", "height_note", "y_min", "y_max", "author", "license", "units", "up", "base_y", "lod0", "lod1",
                "attributes", "panels", "hide_ids", "osm_way_id", "source", "attribution"]
    missing = [k for k in required if k not in meta]
    if missing:
        fail(f"meta.json faltan {missing}")
    if meta.get("version") != 1 or meta.get("id") != "catedral" or meta.get("city_id") != "oaxaca":
        fail("meta.json id/version/city_id")
    if meta.get("center") != CENTER:
        fail(f"meta center {meta.get('center')} != {CENTER}")
    if meta.get("heading_deg") != HEADING_DEG:
        fail(f"meta heading_deg {meta.get('heading_deg')} != {HEADING_DEG}")
    if meta.get("height_m") is not None or meta.get("height_source") is not None:
        fail("meta height_m/height_source deben ser null (altura estimada, no publicada)")
    if meta.get("y_min") != 0 or abs(meta.get("y_max", 0) - HEIGHT_M) > 1e-6:
        fail(f"meta y_min/y_max {meta.get('y_min')}..{meta.get('y_max')} != 0..{HEIGHT_M}")
    hsrc = str(meta.get("height_note", ""))
    if not hsrc.strip() or "estimad" not in hsrc or "20.27" not in hsrc or "34.8" not in hsrc:
        fail(f"meta height_note sin declarar altura estimada 34.8 m y maximo INEGI 20.27 m: {hsrc}")
    if "DECISIONES" in hsrc or "T07b" in hsrc or "T07b" in str(meta.get("source", "")):
        fail("meta con referencias a DECISIONES o T07b")
    if meta.get("license") != "CC-BY-4.0":
        fail(f"meta license {meta.get('license')}")
    if meta.get("units") != "m" or meta.get("up") != "Y" or meta.get("base_y") != 0:
        fail("meta unidades/up/base_y")
    if meta.get("attributes") != ["COLOR_0", "NORMAL", "TEXCOORD_0", "_PANEL"]:
        fail(f"meta attributes {meta.get('attributes')}")
    if meta.get("lod0") != "lod0.glb" or meta.get("lod1") != "lod1.glb":
        fail("meta nombres lod")
    author = str(meta.get("author", ""))
    if not author.strip() or "http" in author.lower() or "/" in author:
        fail(f"meta author invalido: {author}")
    if meta.get("panels") != {
        "0": "cantera_verde", "1": "cantera_clara", "2": "piedra_labrada",
        "3": "puerta_roja", "4": "vano", "5": "techo_boveda", "6": "zocalo",
        "7": "campanario", "8": "relieve_cantera", "9": "azulejo", "10": "teja",
        "11": "hierro", "12": "sombra_piedra", "13": "relieve_claro",
        "14": "relieve_asuncion", "15": "marco_labrado", "16": "puerta_cafe",
        "17": "cupulin", "18": "bronce",
    }:
        fail(f"meta panels inesperados: {meta.get('panels')}")
    for key in ("source", "attribution"):
        if not str(meta.get(key, "")).strip():
            fail(f"meta {key} vacio")
    if meta.get("osm_way_id") != OSM_WAY_ID:
        fail(f"meta osm_way_id {meta.get('osm_way_id')}")

    cat = next((x for x in index if x.get("id") == "catedral"), None)
    if cat is None:
        fail("index.json sin catedral")
    else:
        if cat.get("model") is not True:
            fail("index.json catedral model != true")
        if cat.get("height_m") is not None:
            fail(f"index.json catedral height_m deberia ser null (altura estimada, no publicada), es {cat.get('height_m')}")
        if cat.get("heading_deg") != HEADING_DEG:
            fail(f"index.json heading_deg {cat.get('heading_deg')} != {HEADING_DEG}")
        if cat.get("center") != CENTER:
            fail("index.json center != meta center")
        desc = cat.get("description", "")
        if "25.7 m" not in desc or "estimada" not in desc or "no medida" not in desc or "esquema" not in desc:
            fail("index.json description no declara altura 25.7 m estimada, no medida, y esquema")
        if "esquema" not in desc:
            fail("index.json description sin declarar lo esquematico")
        if "—" in desc:
            fail("index.json description con raya larga")
        if len(desc) > 350:
            fail(f"index.json description tiene {len(desc)} caracteres (> 350)")
        if not str(cat.get("source", "")).startswith("https://"):
            fail("index.json source no https")
    modelos = ciudad.get("modelos", {})
    cat_model = modelos.get("catedral", {})
    if cat_model.get("edificiosTapados") != meta.get("hide_ids"):
        fail(f"ciudad.json modelos.catedral.edificiosTapados {cat_model.get('edificiosTapados')} != hide_ids")

    # huella OSM y giro
    osm = json.loads(OSM_PATH.read_text(encoding="utf-8"))
    way = next((e for e in osm["elements"] if e.get("type") == "way" and e.get("id") == OSM_WAY_ID), None)
    if way is None:
        fail(f"way {OSM_WAY_ID} no esta en pipeline/source/osm_lugares.json")
        print("RESULT FAIL")
        return 1
    lonlat = [(p["lon"], p["lat"]) for p in way["geometry"]]
    poly_ll = Polygon(lonlat[:-1] if lonlat[0] == lonlat[-1] else lonlat)
    poly_en = Polygon([lonlat_to_en(lon, lat, CENTER[0], CENTER[1]) for lon, lat in lonlat[:-1]])
    cent = poly_en.centroid
    if math.hypot(cent.x, cent.y) > 0.15:
        fail(f"centro de huella a {math.hypot(cent.x, cent.y):.3f} m del centro del indice")
    else:
        ok(f"centro de huella OSM a {math.hypot(cent.x, cent.y):.3f} m de index.center")
    heading_osm, long_m, short_m, (ux, uy) = mrr_heading(poly_en)
    if abs(((heading_osm - HEADING_DEG + 180) % 360) - 180) > 0.05:
        fail(f"heading_deg {HEADING_DEG} != giro de huella {heading_osm:.4f}")
    else:
        ok(f"giro de huella {heading_osm:.4f} deg -> heading_deg {HEADING_DEG} (MRR {long_m:.2f} x {short_m:.2f} m)")
    # plano local de la huella en ejes del modelo (x=u, z=-v)
    vx, vy = -uy, ux

    def en_to_xz(e, n):
        return (e * ux + n * uy, -(e * vx + n * vy))

    fp_xz = [en_to_xz(e, n) for e, n in poly_en.exterior.coords[:-1]]
    fp_model = Polygon(fp_xz)
    fp_bounds = fp_model.bounds

    # PMTiles: hide_ids, edificio 173079 y 173078
    buildings = read_pmtiles_buildings()
    all_hide = sorted(fid for fid, g, _props in buildings if poly_ll.contains(g.centroid))
    if all_hide != meta.get("hide_ids"):
        fail(f"hide_ids {meta.get('hide_ids')} != centroides dentro de huella {all_hide}")
    else:
        ok(f"hide_ids {all_hide} = edificios con centroide dentro de la huella")
    g173079_ll = next((g for fid, g, _p in buildings if fid == BUILDING_ID), None)
    if g173079_ll is None:
        fail(f"edificio {BUILDING_ID} no encontrado en city.pmtiles")
        print("RESULT FAIL")
        return 1
    g173079_en = Polygon([lonlat_to_en(x, y, CENTER[0], CENTER[1]) for x, y in g173079_ll.exterior.coords])
    south = next((g for fid, g, _p in buildings if fid == SOUTH_BUILDING_ID), None)
    if south is not None and poly_ll.contains(south.centroid):
        fail("el edificio del sureste 173078 cae dentro de la huella")
    elif south is not None:
        ok(f"edificio sureste {SOUTH_BUILDING_ID} fuera de la huella (no se modela ni se oculta)")
    heading_pm, long_pm, short_pm, _ = mrr_heading(g173079_en)
    if abs(((heading_pm - HEADING_DEG + 180) % 360) - 180) >= 1.0:
        fail(f"heading_deg {HEADING_DEG} difiere {abs(heading_pm - HEADING_DEG):.3f} deg del edificio 173079")
    else:
        ok(f"giro contra PMTiles 173079: {heading_pm:.4f} deg, error {abs(heading_pm - HEADING_DEG):.3f} deg (< 1)")
    cent_pm = g173079_en.centroid
    if math.hypot(cent_pm.x, cent_pm.y) >= 1.0:
        fail(f"centroide PMTiles 173079 a {math.hypot(cent_pm.x, cent_pm.y):.3f} m del origen")
    else:
        ok(f"centroide PMTiles 173079 a {math.hypot(cent_pm.x, cent_pm.y):.3f} m del origen (< 1 m)")

    # GLB
    stats = {}
    for lod in (0, 1):
        st = check_glb(lod, meta)
        if st:
            stats[lod] = st
    if len(stats) == 2:
        b0, b1 = stats[0]["bounds"], stats[1]["bounds"]
        if any(abs(b0[i] - b1[i]) > 0.01 for i in range(6)):
            fail(f"lod0 y lod1 con bounds distintos: {b0} vs {b1}")
        else:
            ok(f"lod0 y lod1 mismo eje/centro/altura: bounds={tuple(round(v, 3) for v in b0)}")
        if stats[0]["png"] != stats[1]["png"]:
            fail("atlas distinto entre lod0 y lod1")
        for lod, st in stats.items():
            xmin, xmax, ymin, ymax, zmin, zmax = st["bounds"]
            diffs = [abs(xmin - fp_bounds[0]), abs(xmax - fp_bounds[2]),
                     abs(zmin - fp_bounds[1]), abs(zmax - fp_bounds[3])]
            if max(diffs) > 0.25:
                fail(f"lod{lod} bounds XZ {st['bounds']} no coinciden con huella {fp_bounds}")
            else:
                ok(f"lod{lod} planta XZ a <= {max(diffs):.3f} m de los bordes de la huella")
            pos = st["pos"]
            max_out = 0.0
            outside = 0
            buf = fp_model.buffer(0.03)
            for x, y, z in pos:
                pt = Point(float(x), float(z))
                if not buf.contains(pt):
                    outside += 1
                    max_out = max(max_out, pt.distance(fp_model))
            if outside:
                fail(f"lod{lod} {outside} vertices fuera de la huella (+3 cm), max {max_out:.3f} m")
            else:
                ok(f"lod{lod} todos los vertices XZ dentro de la huella (+3 cm)")
            # esquinas del plan vs PMTiles 173079 (matriz del renderer)
            h = math.radians(meta["heading_deg"])
            ch, sh = math.cos(h), math.sin(h)
            corners = [(xmin, zmin), (xmax, zmin), (xmax, zmax), (xmin, zmax)]
            mc = list(g173079_en.minimum_rotated_rectangle.exterior.coords)[:-1]
            model_en = [(x * ch - z * sh, -(x * sh + z * ch)) for x, z in corners]
            err = max(min(math.hypot(mx - ex, my - ey) for ex, ey in model_en) for mx, my in mc)
            if err >= 1.0:
                fail(f"lod{lod} esquinas del plan a {err:.3f} m de PMTiles 173079 (>= 1 m)")
            else:
                ok(f"lod{lod} esquinas del plan a {err:.3f} m de PMTiles 173079 (< 1 m)")
        # giro opuesto debe fallar
        h = math.radians(-meta["heading_deg"])
        ch, sh = math.cos(h), math.sin(h)
        xmin, xmax, _, _, zmin, zmax = stats[1]["bounds"]
        corners = [(xmin, zmin), (xmax, zmin), (xmax, zmax), (xmin, zmax)]
        mc = list(g173079_en.minimum_rotated_rectangle.exterior.coords)[:-1]
        wrong = [(x * ch - z * sh, -(x * sh + z * ch)) for x, z in corners]
        err_wrong = max(min(math.hypot(mx - ex, my - ey) for ex, ey in wrong) for mx, my in mc)
        if err_wrong > 1.0:
            ok(f"heading opuesto (-{meta['heading_deg']}) falla con {err_wrong:.2f} m (> 1 m)")
        else:
            fail(f"heading opuesto no falla: {err_wrong:.3f} m")
    if FAILS:
        print(f"RESULT FAIL ({len(FAILS)} failures)")
        return 1
    print("RESULT PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
