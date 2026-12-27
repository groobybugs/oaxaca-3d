#!/usr/bin/env python3
"""Find Overture footprints (Microsoft or Google, never OpenStreetMap) that are not real roofs.

Writes a sorted JSON object `{overture_id: motivo}` with one of four motives:
- `sin_techo`: area >= 100 m2, <15 % of rasterized pixels at INEGI >= 2 m and <15 % at Google presence >= 0.5.
  On footprints >=15 m2 with >=20 % of their area inside OSM `leisure=pitch` polygons
  (`pipeline/source/osm_verde.json`), INEGI >=2 m share <15 % and Google presence median <0.5, or INEGI
  max <1 m with Google height median <2 m (small ML blobs and flat court slabs on pitches, invisible as
  roofs in both sensors).
- `aeropuerto`: >=50 % of area inside runway, taxiway or apron polygons of `public/data/aeropuerto.geojson`
  (any area). Kept (exception) when INEGI >= 4 m covers >=50 % of its area and Google presence median >= 0.5.
- `demolido`: >=50 % of area inside OSM way 255181842 (old Estadio Eduardo Vasconcelos, demolished from
  2025-10-01); the new stadium has no public plan and nothing is drawn in its place.
- `arbol`: INEGI p75 > 15 m (same measurement as build_heights.py) and median Google presence < 0.15.

Priority when several motives apply: `aeropuerto`, `demolido`, `arbol`, `sin_techo`.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import rasterio
import shapely
from pyproj import Transformer
from rasterio.features import rasterize
from shapely.geometry import Polygon, shape

import build_heights as bh
import huellas_faltantes as hf

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CIUDAD = json.loads((PROJECT_ROOT / "ciudad.json").read_text(encoding="utf-8"))
DEFAULT_BBOX = ",".join(f"{v:.3f}" for v in CIUDAD["bbox"])
DEFAULT_WORKDIR = Path(__file__).resolve().parent / ".cache" / "work"
DEFAULT_OUT = PROJECT_ROOT / "pipeline" / "source" / "huellas_falsas.json"
DEFAULT_AIRPORT = PROJECT_ROOT / "public" / "data" / "aeropuerto.geojson"
DEFAULT_LUGARES = PROJECT_ROOT / "pipeline" / "source" / "osm_lugares.json"
DEFAULT_VERDE = PROJECT_ROOT / "pipeline" / "source" / "osm_verde.json"
UTM = CIUDAD["pipeline"]["inegi"]["utm"]

ALLOWED_SOURCES = {"Microsoft ML Buildings", "Google Open Buildings"}
AIRPORT_KINDS = {"runway", "taxiway", "apron"}
AIRPORT_MIN_SHARE = 0.5
HANGAR_MIN_HEIGHT_M = 4.0
HANGAR_MIN_AREA_SHARE = 0.5
HANGAR_MIN_PRESENCE = 0.5
DEMOLISHED_WAY_ID = 255181842
DEMOLISHED_MIN_SHARE = 0.5
MIN_AREA_M2 = 100.0
MIN_HEIGHT_M = 2.0
MIN_PRESENCE = 0.5
MAX_FRACTION = 0.15
TREE_MIN_INEGI_M = 15.0
TREE_MAX_PRESENCE = 0.15
COURT_MIN_AREA_M2 = 15.0
COURT_MIN_SHARE = 0.2
COURT_MAX_PRESENCE_MED = 0.5
COURT_MAX_INEGI_MAX_M = 1.0
COURT_MAX_GOOGLE_H_MED_M = 2.0


def tree_indices(geoms, src_ok, H, pres, tr) -> set[int]:
    """Exact INEGI p75 / Google median presence test like build_heights.py, with bbox prefilter."""
    mask = rasterize(geoms, out_shape=H.shape, transform=tr, dtype="uint8") > 0
    dx_s, dy_s = bh.footprint_shift(H, mask)
    del mask
    cell = bh.CELL_PX
    out = set()
    for i, g in enumerate(geoms):
        if not src_ok[i]:
            continue
        minx, miny, maxx, maxy = g.bounds
        uc0, ur0 = max(int((minx - tr.c) / tr.a), 0), max(int((maxy - tr.f) / tr.e), 0)
        uc1 = min(int(np.ceil((maxx - tr.c) / tr.a)) + 1, H.shape[1])
        ur1 = min(int(np.ceil((miny - tr.f) / tr.e)) + 1, H.shape[0])
        if uc1 <= uc0 or ur1 <= ur0:
            continue
        pc0, pr0 = max(uc0 - 3, 0), max(ur0 - 3, 0)
        pc1, pr1 = min(uc1 + 3, H.shape[1]), min(ur1 + 3, H.shape[0])
        if float(H[pr0:pr1, pc0:pc1].max()) <= TREE_MIN_INEGI_M:
            continue
        wtr = tr * rasterio.Affine.translation(uc0, ur0)
        inside = rasterize([(g, 1)], out_shape=(ur1 - ur0, uc1 - uc0), transform=wtr, dtype="uint8")
        if not inside.any():
            inside = rasterize([(g, 1)], out_shape=inside.shape, transform=wtr, dtype="uint8", all_touched=True)
        rows, cols = np.nonzero(inside)
        rows, cols = rows + ur0, cols + uc0
        if not len(rows):
            continue
        dx, dy = (int(s[rows[0] // cell, cols[0] // cell]) for s in (dx_s, dy_s))
        vals = H[np.clip(rows + dy, 0, H.shape[0] - 1), np.clip(cols + dx, 0, H.shape[1] - 1)]
        if float(np.percentile(vals, 75)) > TREE_MIN_INEGI_M and float(np.median(pres[rows, cols])) < TREE_MAX_PRESENCE:
            out.add(i)
    return out


def court_indices(geoms, src_ok, alto, H, pres, gh, tr, verde_path: Path) -> set[int]:
    """Footprints >=15 m2 at least 20 % inside OSM leisure=pitch without roof signal."""
    verde = json.loads(verde_path.read_text(encoding="utf-8"))
    to_utm = Transformer.from_crs(4326, UTM, always_xy=True)
    courts = []
    for el in verde.get("elements", []):
        tags = el.get("tags") or {}
        if el.get("type") != "way" or tags.get("leisure") != "pitch" or len(el.get("geometry") or []) < 4:
            continue
        ll = Polygon([(p["lon"], p["lat"]) for p in el["geometry"]])
        gu = shapely.transform(ll, lambda a: np.column_stack(to_utm.transform(a[:, 0], a[:, 1])))
        courts.append(gu)
    court_union = shapely.union_all(np.array(courts, dtype=object))
    cand = np.where(src_ok & (alto[1:] < MAX_FRACTION))[0]
    out = set()
    for i in cand:
        g = geoms[i]
        area = float(g.area)
        if area < COURT_MIN_AREA_M2 or area <= 0:
            continue
        inter = g.intersection(court_union).area
        if inter / area < COURT_MIN_SHARE:
            continue
        minx, miny, maxx, maxy = g.bounds
        c0 = max(int((minx - tr.c) / tr.a), 0)
        r0 = max(int((maxy - tr.f) / tr.e), 0)
        c1 = min(int(np.ceil((maxx - tr.c) / tr.a)) + 1, H.shape[1])
        r1 = min(int(np.ceil((miny - tr.f) / tr.e)) + 1, H.shape[0])
        if c1 <= c0 or r1 <= r0:
            continue
        wtr = tr * rasterio.Affine.translation(c0, r0)
        inside = rasterize([(g, 1)], out_shape=(r1 - r0, c1 - c0), transform=wtr, dtype="uint8") > 0
        if not inside.any():
            continue
        rr, cc = np.nonzero(inside)
        rr, cc = rr + r0, cc + c0
        vals_h = H[rr, cc]
        vals_p = pres[rr, cc]
        vals_gh = gh[rr, cc]
        pmed = float(np.median(vals_p))
        flat_both = float(vals_h.max()) < COURT_MAX_INEGI_MAX_M and float(np.median(vals_gh)) < COURT_MAX_GOOGLE_H_MED_M
        if pmed < COURT_MAX_PRESENCE_MED or flat_both:
            out.add(int(i))
    return out


def find_false(workdir: Path, bbox, airport_path: Path, lugares_path: Path, verde_path: Path = DEFAULT_VERDE):
    west, south, east, north = bbox
    to_utm = Transformer.from_crs(4326, UTM, always_xy=True)
    xs, ys = to_utm.transform([west, west, east, east], [south, north, south, north])
    bounds = (min(xs) - 60, min(ys) - 60, max(xs) + 60, max(ys) + 60)

    H, tr = hf.inegi_height(workdir, bounds)
    google_h, presence = hf.google_bands(workdir, tr, H.shape)
    raw = hf.load_json_gz(workdir / "overture_building_bbox.json.gz")

    geoms = shapely.transform(
        np.array([shape(r["geometry"]) for r in raw], dtype=object),
        lambda a: np.column_stack(to_utm.transform(a[:, 0], a[:, 1])),
    )
    areas = np.array([g.area for g in geoms])
    lab = rasterize(((g, i + 1) for i, g in enumerate(geoms)), out_shape=H.shape, transform=tr, dtype="int32")
    n = np.bincount(lab.ravel(), minlength=len(geoms) + 1)
    alto = np.bincount(lab.ravel(), weights=(H.ravel() >= MIN_HEIGHT_M).astype(float), minlength=len(geoms) + 1) / np.maximum(n, 1)
    pres = np.bincount(lab.ravel(), weights=(presence.ravel() >= MIN_PRESENCE).astype(float), minlength=len(geoms) + 1) / np.maximum(n, 1)

    src_ok = np.zeros(len(raw), dtype=bool)
    for i, r in enumerate(raw):
        ds = r["props"].get("source_datasets") or []
        src_ok[i] = "OpenStreetMap" not in ds and any(s in ALLOWED_SOURCES for s in ds)

    # Airport surfaces (runway, taxiway, apron polygons already calculated in aeropuerto.geojson).
    aero = json.loads(airport_path.read_text(encoding="utf-8"))
    air_parts = [
        shapely.transform(shape(f["geometry"]), lambda a: np.column_stack(to_utm.transform(a[:, 0], a[:, 1])))
        for f in aero.get("features", []) if (f.get("properties") or {}).get("kind") in AIRPORT_KINDS
    ]
    air_union = shapely.union_all(np.array(air_parts, dtype=object))
    air_frac = np.where(areas > 0, shapely.area(shapely.intersection(geoms, air_union)) / np.maximum(areas, 1e-9), 0.0)

    # Hangar exception measured on each candidate's own raster mask.
    air_cand = src_ok & (air_frac >= AIRPORT_MIN_SHARE)
    hangar_keep = set()
    for i in np.where(air_cand)[0]:
        g = geoms[i]
        minx, miny, maxx, maxy = g.bounds
        c0, r0 = max(int((minx - tr.c) / tr.a), 0), max(int((maxy - tr.f) / tr.e), 0)
        c1 = min(int(np.ceil((maxx - tr.c) / tr.a)) + 1, H.shape[1])
        r1 = min(int(np.ceil((miny - tr.f) / tr.e)) + 1, H.shape[0])
        if c1 <= c0 or r1 <= r0:
            continue
        wtr = tr * rasterio.Affine.translation(c0, r0)
        inside = rasterize([(g, 1)], out_shape=(r1 - r0, c1 - c0), transform=wtr, dtype="uint8") > 0
        if not inside.any():
            inside = rasterize([(g, 1)], out_shape=inside.shape, transform=wtr, dtype="uint8", all_touched=True) > 0
        vals_h = H[r0:r1, c0:c1][inside]
        vals_p = presence[r0:r1, c0:c1][inside]
        a4 = float((vals_h >= HANGAR_MIN_HEIGHT_M).mean()) if len(vals_h) else 0.0
        pmed = float(np.median(vals_p)) if len(vals_p) else 0.0
        if a4 >= HANGAR_MIN_AREA_SHARE and pmed >= HANGAR_MIN_PRESENCE:
            hangar_keep.add(int(i))

    # Demolished stadium polygon from OSM way 255181842.
    lugares = json.loads(lugares_path.read_text(encoding="utf-8"))
    way = next((e for e in lugares.get("elements", []) if e.get("type") == "way" and e.get("id") == DEMOLISHED_WAY_ID), None)
    if way is None or len(way.get("geometry") or []) < 4:
        raise ValueError(f"Missing OSM way {DEMOLISHED_WAY_ID} in {lugares_path}")
    stad_ll = Polygon([(p["lon"], p["lat"]) for p in way["geometry"]])
    stad_utm = shapely.transform(stad_ll, lambda a: np.column_stack(to_utm.transform(a[:, 0], a[:, 1])))
    stad_frac = np.where(areas > 0, shapely.area(shapely.intersection(geoms, stad_utm)) / np.maximum(areas, 1e-9), 0.0)

    trees = tree_indices(geoms, src_ok, H, presence, tr)
    courts = court_indices(geoms, src_ok, alto, H, presence, google_h, tr, verde_path)

    motivos: dict[str, str] = {}
    by_motivo = Counter()
    sources = Counter()
    area_sum = 0.0
    for i, r in enumerate(raw):
        if not src_ok[i]:
            continue
        m = None
        if air_cand[i] and i not in hangar_keep:
            m = "aeropuerto"
        elif stad_frac[i] >= DEMOLISHED_MIN_SHARE:
            m = "demolido"
        elif i in trees:
            m = "arbol"
        elif i in courts or (n[i + 1] > 0 and areas[i] >= MIN_AREA_M2 and alto[i + 1] < MAX_FRACTION and pres[i + 1] < MAX_FRACTION):
            m = "sin_techo"
        if m is not None:
            oid = r["props"]["id"]
            motivos[oid] = m
            by_motivo[m] += 1
            sources[(r["props"].get("source_datasets") or ["?"])[0]] += 1
            area_sum += float(areas[i])

    motivos = dict(sorted(motivos.items()))
    hangar_list = [
        {"id_num": int(i) + 1, "overture_id": raw[i]["props"]["id"], "area_m2": round(float(areas[i]), 1)}
        for i in sorted(hangar_keep)
    ]
    summary = {
        "false_footprints": len(motivos),
        "by_motivo": dict(sorted(by_motivo.items())),
        "area_ha": round(area_sum / 1e4, 2),
        "by_source": dict(sorted(sources.items())),
        "airport_candidates": int(air_cand.sum()),
        "hangar_kept": hangar_list,
    }
    return motivos, summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bbox", default=DEFAULT_BBOX)
    ap.add_argument("--workdir", type=Path, default=DEFAULT_WORKDIR)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--airport", type=Path, default=DEFAULT_AIRPORT)
    ap.add_argument("--lugares", type=Path, default=DEFAULT_LUGARES)
    ap.add_argument("--verde", type=Path, default=DEFAULT_VERDE)
    args = ap.parse_args()

    bbox = [float(v) for v in args.bbox.split(",")]
    motivos, summary = find_false(args.workdir, bbox, args.airport, args.lugares, args.verde)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(motivos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({**summary, "out": str(args.out)}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
