#!/usr/bin/env python3
"""Build categorized real places (points) for the configured city from local Overpass extract.

Input (offline, no network):
  - pipeline/source/osm_lugares.json: Overpass 'out tags geom' (ODbL, OpenStreetMap
    contributors); la fecha base se lee de osm3s.timestamp_osm_base.

Output:
  - public/data/lugares.json: GeoJSON FeatureCollection of Points (< 60 KB gzip)
    with properties name, cat, rank (plus stable unique id).
"""
from __future__ import annotations

import gzip
import json
import math
import re
import unicodedata
from pathlib import Path

from shapely.geometry import LineString, Polygon
from shapely.validation import make_valid

ROOT = Path(__file__).resolve().parent.parent
CIUDAD = json.loads((ROOT / "ciudad.json").read_text(encoding="utf-8"))
OSM_PATH = ROOT / "pipeline" / "source" / "osm_lugares.json"
OUT_PATH = ROOT / "public" / "data" / "lugares.json"

BBOX = tuple(CIUDAD["bbox"])
MERGE_RADIUS_M = 120.0
# Los museos con el mismo nombre a menos de 500 m son el mismo recinto (p. ej. nodo y edificio).
MERGE_RADIUS_BY_CATEGORY = {"museum": 500.0}
ATTRIBUTION = "© OpenStreetMap contributors (ODbL 1.0), datos vía Overpass API"
GENERIC_FUEL_LABEL = "Gasolinera"
# Nombre vigente del estadio de beisbol: el way OSM 255181842 conserva el nombre del estadio
# demolido en 2025; la mayoria de fuentes del repo (canchas.json schemas.baseball.name,
# CANCHAS.md, build_courts.py) lo llaman Estadio Yu'va (como el texto de Wikipedia ES).
BASEBALL_STADIUM_NAME = "Estadio Yu'va"

CATEGORIES = [
    "attraction",
    "mall",
    "supermarket",
    "market",
    "hospital",
    "school",
    "university",
    "theatre",
    "museum",
    "church",
    "stadium",
    "square",
    "government",
    "station",
    "fuel",
    "monument",
    "hotel",
    "library",
]

# Lower rank_base = higher placement priority (used to order rank 1..N).
CATEGORY_PRIORITY = {
    "attraction": 5,
    "hospital": 10,
    "mall": 20,
    "stadium": 30,
    "square": 40,
    "museum": 50,
    "university": 60,
    "theatre": 70,
    "market": 80,
    "government": 90,
    "station": 100,
    "church": 110,
    "supermarket": 120,
    "monument": 130,
    "library": 140,
    "hotel": 150,
    "school": 160,
    "fuel": 170,
}


# Orden de los lugares destacados que deben salir primero (subcadenas normalizadas, sin acentos).
LANDMARK_ORDER = (
    ("zocalo",),
    ("catedral de oaxaca",),
    ("templo de santo domingo de guzman",),
    ("basilica de la soledad",),
    ("teatro macedonio alcala",),
    ("__mercado__",),
    ("jalatlaco",),
    ("xochimilco",),
    ("fortin",),
    ("monte alban",),
)


def normalize_name(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", ascii_name.lower()).strip()


def landmark_rank(item: dict) -> int:
    norm = item["norm_name"]
    best: int | None = None
    for rank, keys in enumerate(LANDMARK_ORDER):
        for key in keys:
            if key == "__mercado__":
                if item["cat"] == "market":
                    best = rank * 2 if best is None else min(best, rank * 2)
            elif key in norm:
                score = rank * 2 + (0 if norm == key else 1)
                best = score if best is None else min(best, score)
    return best if best is not None else len(LANDMARK_ORDER) * 2


def classify(tags: dict) -> str | None:
    shop = tags.get("shop")
    amenity = tags.get("amenity")
    tourism = tags.get("tourism")
    historic = tags.get("historic")
    leisure = tags.get("leisure")
    if amenity == "marketplace":
        return "market"
    if shop == "mall" or shop == "department_store":
        return "mall"
    if shop == "supermarket":
        return "supermarket"
    if amenity == "hospital":
        return "hospital"
    if amenity == "school":
        return "school"
    if amenity in ("university", "college"):
        return "university"
    if amenity in ("theatre", "cinema"):
        return "theatre"
    if tourism == "museum":
        return "museum"
    if tourism == "attraction" and tags.get("name"):
        return "attraction"
    if leisure == "park" and tags.get("name"):
        low = normalize_name(tags["name"])
        if "fortin" in low:
            return "attraction"
    if amenity == "place_of_worship":
        return "church"
    if leisure == "stadium":
        return "stadium"
    if tags.get("place") == "square":
        return "square"
    if leisure == "park" and tags.get("name"):
        low = tags["name"].lower()
        if any(w in low for w in ("plaza", "jardín", "jardin", "zócalo", "zocalo")):
            return "square"
    if amenity in ("townhall", "courthouse") or tags.get("office") == "government":
        return "government"
    if (
        amenity == "bus_station"
        or tags.get("railway") in ("station", "halt")
        or tags.get("public_transport") == "station"
    ):
        return "station"
    if amenity == "fuel":
        return "fuel"
    if historic in ("monument", "memorial"):
        return "monument"
    if tourism == "hotel":
        return "hotel"
    if amenity == "library":
        return "library"
    return None


def display_name(tags: dict, cat: str) -> tuple[str | None, bool]:
    """Return (name, is_real_name). Keeps OSM name except the vigente baseball stadium name."""
    if cat == "stadium" and tags.get("sport") == "baseball":
        return BASEBALL_STADIUM_NAME, True
    raw = tags.get("name")
    if isinstance(raw, str) and raw.strip():
        return raw, True
    if cat == "fuel":
        brand = tags.get("brand") or tags.get("operator")
        if isinstance(brand, str) and brand.strip():
            return brand, False
        return GENERIC_FUEL_LABEL, False
    return None, False


def interior_point(el: dict) -> tuple[float, float] | None:
    etype = el.get("type")
    if etype == "node":
        if "lon" in el and "lat" in el:
            return float(el["lon"]), float(el["lat"])
        return None

    if etype == "way":
        geom = el.get("geometry") or []
        pts = [(float(g["lon"]), float(g["lat"])) for g in geom if "lon" in g and "lat" in g]
        if len(pts) >= 4 and (abs(pts[0][0] - pts[-1][0]) < 1e-7 and abs(pts[0][1] - pts[-1][1]) < 1e-7):
            poly = Polygon(pts)
            if not poly.is_valid:
                poly = make_valid(poly)
                if poly.geom_type == "MultiPolygon":
                    poly = max(poly.geoms, key=lambda g: g.area)
            if poly.geom_type == "Polygon" and poly.area > 0 and not poly.is_empty:
                rp = poly.representative_point()
                return float(rp.x), float(rp.y)
        if len(pts) >= 2:
            line = LineString(pts)
            if line.length > 0:
                mid = line.interpolate(0.5, normalized=True)
                return float(mid.x), float(mid.y)

    # Relations in this extract carry only bounds (no member geometry); ways fallback too.
    bounds = el.get("bounds")
    if bounds:
        lon = (float(bounds["minlon"]) + float(bounds["maxlon"])) / 2.0
        lat = (float(bounds["minlat"]) + float(bounds["maxlat"])) / 2.0
        return lon, lat
    if "lon" in el and "lat" in el:
        return float(el["lon"]), float(el["lat"])
    return None


def inside_bbox(lon: float, lat: float) -> bool:
    return BBOX[0] <= lon <= BBOX[2] and BBOX[1] <= lat <= BBOX[3]


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    r = 6371008.8
    lon1, lat1 = math.radians(a[0]), math.radians(a[1])
    lon2, lat2 = math.radians(b[0]), math.radians(b[1])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(h)))


def build() -> dict:
    raw = json.loads(OSM_PATH.read_text(encoding="utf-8"))
    timestamp = (raw.get("osm3s") or {}).get("timestamp_osm_base")
    if not isinstance(timestamp, str) or not timestamp:
        raise SystemExit("osm_lugares.json no trae osm3s.timestamp_osm_base")
    elements = raw.get("elements", [])
    candidates: list[dict] = []
    stats = {"input_elements": len(elements), "unclassified_or_unnamed_dropped": 0, "outside_bbox_dropped": 0, "merged_duplicates": 0}

    type_order = {"node": 0, "way": 1, "relation": 2}
    for el in elements:
        tags = el.get("tags") or {}
        cat = classify(tags)
        if not cat:
            stats["unclassified_or_unnamed_dropped"] += 1
            continue
        name, is_real_name = display_name(tags, cat)
        if name is None:
            stats["unclassified_or_unnamed_dropped"] += 1
            continue
        pt = interior_point(el)
        if pt is None:
            stats["unclassified_or_unnamed_dropped"] += 1
            continue
        if not inside_bbox(pt[0], pt[1]):
            stats["outside_bbox_dropped"] += 1
            continue
        candidates.append(
            {
                "cat": cat,
                "name": name,
                "norm_name": normalize_name(name),
                "is_real_name": is_real_name,
                "lon": round(pt[0], 6),
                "lat": round(pt[1], 6),
                "osm_type": el["type"],
                "osm_id": el["id"],
            }
        )

    candidates.sort(key=lambda c: (type_order.get(c["osm_type"], 9), c["osm_id"]))

    # Greedy merge of duplicates with same normalized name (or one name contained in the
    # other) + same category within 120 m (500 m for museums). Unnamed fuel carrying the
    # generic label is never merged across distinct elements. Real OSM name text is kept.
    kept: list[dict] = []
    for cand in candidates:
        mergeable = cand["is_real_name"] or cand["name"] != GENERIC_FUEL_LABEL
        match = None
        if mergeable:
            radius_cat = MERGE_RADIUS_BY_CATEGORY.get(cand["cat"], MERGE_RADIUS_M)
            for prev in kept:
                if prev["cat"] != cand["cat"]:
                    continue
                if not (prev["is_real_name"] or cand["is_real_name"]):
                    continue
                same = (
                    prev["norm_name"] == cand["norm_name"]
                    or (prev["norm_name"] and prev["norm_name"] in cand["norm_name"])
                    or (cand["norm_name"] and cand["norm_name"] in prev["norm_name"])
                )
                if not same:
                    continue
                if haversine_m((prev["lon"], prev["lat"]), (cand["lon"], cand["lat"])) <= radius_cat:
                    match = prev
                    break
        if match is None:
            kept.append(cand)
        else:
            stats["merged_duplicates"] += 1
            # Prefer a way/relation (building footprint) over a bare node for the same place.
            if match["osm_type"] == "node" and cand["osm_type"] != "node":
                match.update(cand)

    kept.sort(
        key=lambda c: (
            landmark_rank(c),
            CATEGORY_PRIORITY[c["cat"]],
            c["name"],
            c["osm_type"],
            c["osm_id"],
        )
    )

    features = []
    counts = {cat: 0 for cat in CATEGORIES}
    seen_ids: set[str] = set()
    for rank, item in enumerate(kept, start=1):
        fid = f"{item['osm_type'][0]}{item['osm_id']}"
        if fid in seen_ids:
            fid = f"{fid}-{rank}"
        seen_ids.add(fid)
        counts[item["cat"]] += 1
        features.append(
            {
                "type": "Feature",
                "id": fid,
                "properties": {
                    "id": fid,
                    "name": item["name"],
                    "cat": item["cat"],
                    "rank": rank,
                },
                "geometry": {
                    "type": "Point",
                    "coordinates": [item["lon"], item["lat"]],
                },
            }
        )

    out = {
        "type": "FeatureCollection",
        "name": f"{CIUDAD['nombre']} lugares",
        "attribution": ATTRIBUTION,
        "license": "ODbL-1.0",
        "timestamp_osm_base": timestamp,
        "bbox": list(BBOX),
        "counts": counts,
        "total": len(features),
        "features": features,
    }
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    OUT_PATH.write_text(text, encoding="utf-8")
    gz_bytes = len(gzip.compress(text.encode("utf-8"), compresslevel=9))
    stats["features"] = len(features)
    stats["gzip_bytes"] = gz_bytes
    stats["counts"] = counts
    print(json.dumps(stats, ensure_ascii=False))
    if gz_bytes >= 60 * 1024:
        raise SystemExit(f"lugares.json exceeds 60 KB gzip: {gz_bytes}")
    return out


if __name__ == "__main__":
    build()
