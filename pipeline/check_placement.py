"""Fails if anything that stands on the ground is inside a building or on the asphalt.

Usage: python pipeline/check_placement.py   (after regenerating the data)
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import os
import sys
from pathlib import Path

import shapely
from shapely.geometry import Point, shape
from shapely.strtree import STRtree

from clearance import KX, KY, PMTILES_PATH, PROJECT_ROOT, Clearance

DATA = PMTILES_PATH.parent
EXEMPT_HIT_IDS = {"zocalo", "alameda", "monte-alban"}
_MERC_R = 6378137.0


def _local_to_lonlat(east: float, north: float, origin: list[float]) -> tuple[float, float]:
    """Inversa de build_green.local_meters (Web Mercator local del origen de plazas)."""
    lat0 = math.radians(origin[1])
    s = 1.0 / (2.0 * math.pi * _MERC_R * math.cos(lat0))
    x0 = (origin[0] + 180.0) / 360.0
    y0 = (1.0 - math.asinh(math.tan(lat0)) / math.pi) / 2.0
    xm = x0 + east * s
    ym = y0 - north * s
    return xm * 360.0 - 180.0, math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * ym))))


def _decode_arboles(d: dict) -> list[tuple[str, float, float]]:
    """Lee el manifiesto y todas las zonas: árboles/plantas (6 B) y arbustos (4 B)."""
    if not isinstance(d, dict) or "zones" not in d:
        # Compatibilidad con el formato viejo (lista suelta).
        return [("tree", r[0], r[1]) for r in (d["trees"] if isinstance(d, dict) else d)]
    origin = [float(d["origin"][0]), float(d["origin"][1])]
    zone_m = float(d["zoneM"])
    prec = float(d["precisionM"])
    sources = list(d.get("sources") or [])
    rows: list[tuple[str, float, float]] = []
    for key in d["zones"]:
        z = json.loads((DATA / "arboles" / f"{key}.json").read_text(encoding="utf-8"))
        cx, cy = (int(v) for v in str(key).split("_"))
        tb = base64.b64decode(z.get("t") or "")
        n = int(z.get("n") or 0)
        if len(tb) < n * 6:
            raise SystemExit(f"Zona {key}: faltan bytes de árboles")
        for i in range(n):
            val = int.from_bytes(tb[i * 6 : i * 6 + 6], "little")
            dx = val & 0x7FF
            dy = (val >> 11) & 0x7FF
            src = (val >> 39) & 0x07
            lon, lat = _local_to_lonlat(cx * zone_m + dx * prec, cy * zone_m + dy * prec, origin)
            kind = "recreacion" if (src < len(sources) and sources[src] == "recreacion") else "tree"
            rows.append((kind, lon, lat))
        sn = int(z.get("sn") or 0)
        sb = base64.b64decode(z.get("s") or "")
        if len(sb) < sn * 5:
            raise SystemExit(f"Zona {key}: faltan bytes de arbustos")
        for i in range(sn):
            val = int.from_bytes(sb[i * 5 : i * 5 + 5], "little")
            dx = val & 0x7FF
            dy = (val >> 11) & 0x7FF
            lon, lat = _local_to_lonlat(cx * zone_m + dx * prec, cy * zone_m + dy * prec, origin)
            rows.append(("arbusto", lon, lat))
    return rows


# Trees keep their real mapped position: a crown over the kerb is normal, a trunk in a lane is not.
SETS = {
    "mobiliario.json": lambda d: [(r[0], r[1], r[2]) for r in d],
    "canchas.json": lambda d: [(r[0], r[1], r[2]) for r in d["props"]],
    "parque.json": lambda d: [(r[0], r[1], r[2]) for r in d],
    "arboles.json": _decode_arboles,
    "partidos.json": lambda d: [(r[0], r[1], r[2]) for r in d if "stadium" not in r],
}
# Dos objetos del mismo o distinto conjunto a menos de 0.5 m se dibujan encimados.
OVERLAP_M = 0.5


def _find_huellas(explicit: str | None) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    env_h = os.environ.get("HUELLAS_HITOS")
    if env_h:
        candidates.append(Path(env_h))
    candidates.append(PROJECT_ROOT / "pipeline" / "data" / "huellas_hitos.geojson")
    for c in candidates:
        if c.exists():
            return c
    return None


def _load_court_geoms():
    """Polígonos de canchas, pistas, juegos y agua donde no debe haber árbol/arbusto/planta."""
    geoms = []
    for rel, kinds in (
        ("pipeline/data/verde.geojson", {"pitch"}),
        ("pipeline/data/suelos.geojson", {"playground", "track", "water", "pool"}),
        ("public/data/aeropuerto.geojson", {"runway", "taxiway", "apron", "pad", "mark"}),
    ):
        path = PROJECT_ROOT / rel
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for f in data.get("features", []):
            if str((f.get("properties") or {}).get("kind", "")) in kinds:
                g = shape(f["geometry"])
                if not g.is_empty:
                    geoms.append(g)
    return geoms, (STRtree(geoms) if geoms else None)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--huellas", default=None, help="huellas_hitos.geojson (o usar HUELLAS_HITOS)")
    args = ap.parse_args()
    clear = Clearance()
    bad = 0
    all_rows: list[tuple[str, str, float, float]] = []
    tree_rows: list[tuple[str, float, float]] = []
    for name, points in SETS.items():
        rows = points(json.loads((DATA / name).read_text(encoding="utf-8")))
        all_rows.extend((name, r[0], r[1], r[2]) for r in rows)
        if name == "arboles.json":
            tree_rows = [(r[0], r[1], r[2]) for r in rows]
            from collections import Counter
            print("arboles.json kinds:", dict(Counter(r[0] for r in tree_rows)))
        # 0.1 m tolerance: coordinates are rounded.
        wall = [r for r in rows if not clear.free(r[1], r[2], wall_m=0.0, kerb_m=-1.0)]
        road = [r for r in rows if not clear.free(r[1], r[2], wall_m=-1.0, kerb_m=0.0)]
        print(f"{name}: {len(rows)} objects, {len(wall)} in buildings, {len(road)} on asphalt")
        for row in (wall + road)[:4]:
            print("   ", *row)
        bad += len(wall) + len(road)

    # Canchas / pistas / agua: solo árboles, arbustos y plantas del jardín.
    court_geoms, court_tree = _load_court_geoms()
    on_court = []
    if court_tree is not None:
        for kind, lon, lat in tree_rows:
            pt = Point(lon, lat)
            if len(court_tree.query(pt, predicate="intersects")):
                on_court.append((kind, lon, lat))
    print(f"arboles.json: {len(on_court)} arboles/arbustos/plantas sobre canchas, pistas o agua")
    for row in on_court[:8]:
        print("   ", *row)
    bad += len(on_court)

    # Huellas de hitos (opcional si no está el archivo): los medidos pueden estar en Zócalo/Alameda/Monte Albán;
    # arbustos y plantas recreadas no pueden estar en ninguna huella.
    huellas = _find_huellas(args.huellas)
    if huellas is not None:
        hdata = json.loads(huellas.read_text(encoding="utf-8"))
        hit_geoms = []
        for f in hdata.get("features", []):
            fid = str((f.get("properties") or {}).get("id", ""))
            g = shape(f["geometry"])
            if not g.is_valid:
                g = g.buffer(0)
            hit_geoms.append((fid, g))
        hit_tree = STRtree([g for _fid, g in hit_geoms])
        in_hit = []
        for kind, lon, lat in tree_rows:
            pt = Point(lon, lat)
            for idx in hit_tree.query(pt, predicate="intersects"):
                fid = hit_geoms[int(idx)][0]
                if kind == "tree" and fid in EXEMPT_HIT_IDS:
                    continue
                in_hit.append((kind, fid, lon, lat))
                break
        print(f"huellas_hitos ({huellas.name}): {len(in_hit)} objetos en huellas prohibidas")
        for row in in_hit[:8]:
            print("   ", *row)
        bad += len(in_hit)
    else:
        print("huellas_hitos: archivo no encontrado (usa --huellas o HUELLAS_HITOS); omitido")

    # Overlap: two objects closer than OVERLAP_M on the ground.
    cell = OVERLAP_M
    grid: dict[tuple[int, int], list[int]] = {}
    overlaps: list[tuple[float, tuple, tuple]] = []
    for i, (name, kind, lon, lat) in enumerate(all_rows):
        gx = int((lon + 180.0) * KX / cell)
        gy = int(lat * KY / cell)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((gx + dx, gy + dy), []):
                    oname, okind, olon, olat = all_rows[j]
                    dlat = (lat - olat) * KY
                    dlon = (lon - olon) * KX
                    dist = (dlon * dlon + dlat * dlat) ** 0.5
                    if dist < OVERLAP_M:
                        overlaps.append((dist, (name, kind, lon, lat), (oname, okind, olon, olat)))
        grid.setdefault((gx, gy), []).append(i)
    print(f"overlaps < {OVERLAP_M} m: {len(overlaps)}")
    for dist, a, b in overlaps[:8]:
        print(f"   {dist:.3f} m", a[0], a[1], "vs", b[0], b[1])
    bad += len(overlaps)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()