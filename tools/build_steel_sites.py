#!/usr/bin/env python3
"""Build the MOLGANG steelworks terrain dataset from OpenStreetMap.

Two stages, both cached on disk (tools/.steel_cache/, gitignored):

1. WORLD INDEX — every mapped steel plant on Earth we can find, via three
   Overpass strategies (explicit product/industrial tags plus multilingual
   name patterns and famous operator names), deduplicated by proximity.
   -> web/steelworks/data/index.json  (id, name, lat, lon per site)

2. SITE TERRAIN — for a curated worldwide subset (plus anything passed on
   the command line): the real surroundings of the plant, compacted for
   the game engine: building footprints, rivers/canals, water polygons,
   coastline (delta detection), rail and main roads, in local metres
   around the plant centre.
   -> web/steelworks/data/sites/<id>.json

Data © OpenStreetMap contributors, ODbL — attribution is embedded in every
output file and must be shown in the game UI. No photos are scraped; the
game renders the environment procedurally from these vectors.

Usage:
  python3 tools/build_steel_sites.py index            # stage 1
  python3 tools/build_steel_sites.py details [N]      # stage 2 (default 48)
  python3 tools/build_steel_sites.py site <id> [...]  # specific site(s)
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "web", "steelworks", "data")
CACHE = os.path.join(ROOT, "tools", ".steel_cache")
UA = "MOLGANG-steelworks/1.0 (educational chemistry game; contact develuse@gmail.com)"
ENDPOINT = "https://overpass-api.de/api/interpreter"
ATTRIBUTION = "Map data (c) OpenStreetMap contributors, ODbL 1.0 - openstreetmap.org/copyright"

# Multilingual "steelworks" name patterns + famous integrated-steel operators.
NAME_RE = (
    "[Ss]teel ?[Ww]orks|[Ss]teelworks|[Ss]teel [Pp]lant|[Ss]teel [Mm]ill|"
    "[Ii]ron ?[Ww]orks|Stahlwerk|H[uü]ttenwerk|Aci[eé]rie|acer[ií]a|"
    "siderurg|sider[uú]rgic|[Ss]taalfabriek|[Hh]oogovens|"
    "製鉄所|製鐵所|製鋼|钢铁|鋼鐵|제철소|металлургическ|"
    "Tata Steel|ArcelorMittal|POSCO|Nippon Steel|Baosteel|Baowu|"
    "[Tt]hyssen[Kk]rupp Steel|U\\.? ?S\\.? Steel|Nucor|JSW Steel|"
    "voestalpine|SSAB|Salzgitter|Dillinger|JFE Steel|Hyundai Steel|"
    "EVRAZ|NLMK|Severstal|Magnitogorsk|Gerdau|Ternium|"
    "British Steel|Liberty Steel|Celsa|Acciaierie"
)

def exact_tag_queries():
    """Global exact-tag queries: value-indexed in Overpass, fast."""
    qs = []
    for val in ("steel", "pig_iron", "iron", "steel;iron", "iron;steel"):
        qs.append(f'[out:json][timeout:240];nwr["man_made"="works"]'
                  f'["product"="{val}"];out center tags;')
    for val in ("steel", "steelworks", "blast_furnace", "steel_mill"):
        qs.append(f'[out:json][timeout:240];nwr["industrial"="{val}"];'
                  'out center tags;')
    return qs


def band_query(lo, hi):
    bbox = f"(-60,{lo},75,{hi})"
    return (f'[out:json][timeout:300][maxsize:536870912];'
            f'(nwr["landuse"="industrial"]["name"~"{NAME_RE}"]{bbox};'
            f'nwr["man_made"="works"]["name"~"{NAME_RE}"]{bbox};);'
            'out center tags;')


def fetch_band(lo, hi):
    """Fetch one longitude band of the heavy name-regex search; on a
    gateway timeout split the band and recurse (cache keeps successes)."""
    r = overpass(band_query(lo, hi), soft=True)
    if r is not None:
        return [r]
    if hi - lo <= 12:
        print(f"[index] band {lo}..{hi} keeps failing -> skipped")
        return []
    mid = (lo + hi) // 2
    print(f"[index] band {lo}..{hi} timed out -> splitting")
    return fetch_band(lo, mid) + fetch_band(mid, hi)

# Curated worldwide subset that always gets terrain detail (matched to the
# nearest index entry within 15 km). Name, lat, lon (approximate centre).
CURATED = [
    ("Tata Steel IJmuiden NL", 52.4847, 4.6063),
    ("ArcelorMittal Gent BE", 51.1837, 3.7760),
    ("ArcelorMittal Dunkerque FR", 51.0244, 2.2942),
    ("ArcelorMittal Fos-sur-Mer FR", 43.4489, 4.8850),
    ("Tata Steel Port Talbot UK", 51.5730, -3.7860),
    ("British Steel Scunthorpe UK", 53.5820, -0.6180),
    ("ThyssenKrupp Duisburg DE", 51.4870, 6.7280),
    ("HKM Duisburg DE", 51.3600, 6.7300),
    ("Salzgitter DE", 52.1380, 10.4110),
    ("Dillinger Huette DE", 49.3510, 6.7370),
    ("voestalpine Linz AT", 48.2740, 14.3350),
    ("SSAB Raahe FI", 64.6520, 24.4230),
    ("SSAB Oxeloesund SE", 58.6620, 17.1050),
    ("ArcelorMittal Bremen DE", 53.1290, 8.7050),
    ("Acciaierie d'Italia Taranto IT", 40.5070, 17.2130),
    ("ArcelorMittal Asturias Gijon ES", 43.5560, -5.6870),
    ("Ternium/ArcelorMittal Tubarao BR", -20.2560, -40.2480),
    ("Gerdau Ouro Branco BR", -20.5060, -43.7580),
    ("US Steel Gary Works US", 41.6180, -87.3200),
    ("Cleveland-Cliffs Burns Harbor US", 41.6300, -87.1370),
    ("Cleveland-Cliffs Indiana Harbor US", 41.6560, -87.4400),
    ("Cleveland-Cliffs Cleveland US", 41.4650, -81.6750),
    ("US Steel Mon Valley Braddock US", 40.3930, -79.8620),
    ("Nucor Berkeley US", 33.0480, -79.9210),
    ("Stelco Lake Erie CA", 42.7920, -80.0900),
    ("ArcelorMittal Dofasco Hamilton CA", 43.2680, -79.8210),
    ("AHMSA Monclova MX", 26.9000, -101.4300),
    ("POSCO Pohang KR", 36.0110, 129.3720),
    ("POSCO Gwangyang KR", 34.9210, 127.7550),
    ("Hyundai Steel Dangjin KR", 36.9970, 126.6900),
    ("Nippon Steel Kimitsu JP", 35.3170, 139.8900),
    ("Nippon Steel Yawata JP", 33.8990, 130.8060),
    ("JFE Steel Fukuyama JP", 34.4470, 133.4450),
    ("Nippon Steel Kashima JP", 35.9200, 140.6960),
    ("Baowu Baoshan Shanghai CN", 31.4360, 121.4830),
    ("Shougang Jingtang Caofeidian CN", 39.2110, 118.9600),
    ("Ansteel Anshan CN", 41.1050, 122.9600),
    ("China Steel Kaohsiung TW", 22.5310, 120.3750),
    ("Formosa Ha Tinh VN", 18.0700, 106.4300),
    ("Tata Steel Jamshedpur IN", 22.7870, 86.1970),
    ("JSW Vijayanagar IN", 15.1750, 76.6350),
    ("SAIL Bhilai IN", 21.1900, 81.3800),
    ("SAIL Rourkela IN", 22.2130, 84.8580),
    ("Qatar Steel Mesaieed QA", 24.9900, 51.5540),
    ("Erdemir Eregli TR", 41.2600, 31.4560),
    ("ArcelorMittal Temirtau KZ", 50.0550, 72.9270),
    ("BlueScope Port Kembla AU", -34.4660, 150.8940),
    ("ArcelorMittal Vanderbijlpark ZA", -26.6810, 27.8140),
    ("El Dekheila / EZDK Alexandria EG", 31.1520, 29.7940),
    ("Magnitogorsk MMK RU", 53.4180, 59.0530),
]

os.makedirs(CACHE, exist_ok=True)
os.makedirs(os.path.join(DATA, "sites"), exist_ok=True)


def overpass(query: str, tries=5, soft=False):
    """Cached Overpass call with polite backoff.

    soft=True returns None instead of raising, so a flaky server never
    kills a batch — the cache makes every rerun resume where it left off.
    """
    key = hashlib.sha256(query.encode()).hexdigest()[:24]
    cpath = os.path.join(CACHE, key + ".json")
    if os.path.exists(cpath):
        with open(cpath) as fh:
            return json.load(fh)
    if os.environ.get("STEEL_OFFLINE"):
        if soft:
            return None
        raise RuntimeError("offline mode and not cached")
    body = urllib.parse.urlencode({"data": query}).encode()
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(ENDPOINT, data=body,
                                         headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=360) as r:
                out = json.load(r)
            with open(cpath, "w") as fh:
                json.dump(out, fh)
            time.sleep(3.0)  # be polite between uncached calls
            return out
        except Exception as exc:  # noqa: BLE001 - retry any transport error
            last = exc
            time.sleep(15.0 * (attempt + 1))
    if soft:
        print(f"[warn] overpass gave up ({last}); rerun later fills this gap")
        return None
    raise RuntimeError(f"overpass failed after {tries} tries: {last}")


def haversine_km(a_lat, a_lon, b_lat, b_lon):
    r = 6371.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp = p2 - p1
    dl = math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


# --------------------------------------------------------------- stage 1 --
def build_index():
    seen = {}
    results = []
    queries = exact_tag_queries()
    for i, q in enumerate(queries):
        print(f"[index] exact query {i + 1}/{len(queries)} ...", flush=True)
        r = overpass(q, soft=True)
        if r is not None:
            results.append(r)
    for lo in range(-180, 180, 45):
        print(f"[index] name band {lo}..{lo + 45} ...", flush=True)
        results.extend(fetch_band(lo, lo + 45))
    for data in results:
        for e in data.get("elements", []):
            tags = e.get("tags", {})
            name = tags.get("name") or tags.get("operator")
            if not name:
                continue
            c = e.get("center") or {"lat": e.get("lat"), "lon": e.get("lon")}
            if c["lat"] is None:
                continue
            sid = f"{e['type'][0]}{e['id']}"
            seen[sid] = {"id": sid, "name": name,
                         "lat": round(c["lat"], 5), "lon": round(c["lon"], 5)}
    # Deduplicate: merge entries within 2.5 km, keep the longest name
    # (usually the full works polygon rather than a sub-feature).
    sites = []
    for s in sorted(seen.values(), key=lambda x: -len(x["name"])):
        if any(haversine_km(s["lat"], s["lon"], t["lat"], t["lon"]) < 2.5
               for t in sites):
            continue
        sites.append(s)
    sites.sort(key=lambda s: (s["name"].lower(), s["id"]))
    # Preserve detail markings and curated fallback entries from any
    # existing index, so an index refresh never orphans built site files.
    old_path = os.path.join(DATA, "index.json")
    if os.path.exists(old_path):
        with open(old_path) as fh:
            old = json.load(fh)
        have = {s["id"] for s in sites}
        for s in old.get("sites", []):
            if s.get("detail") or s["id"].startswith("c"):
                if s["id"] in have:
                    next(t for t in sites if t["id"] == s["id"])["detail"] = \
                        s.get("detail", False)
                else:
                    sites.append(s)
    out = {"generated": time.strftime("%Y-%m-%d"),
           "attribution": ATTRIBUTION,
           "count": len(sites), "sites": sites,
           "detailed": sorted({s["id"] for s in sites if s.get("detail")})}
    with open(os.path.join(DATA, "index.json"), "w") as fh:
        json.dump(out, fh, separators=(",", ":"))
    print(f"[index] {len(sites)} steel sites -> data/index.json")
    return out


# --------------------------------------------------------------- stage 2 --
def _local_xy(lat0, lon0):
    kx = 111320.0 * math.cos(math.radians(lat0))
    ky = 110540.0
    def conv(lat, lon):
        return (round((lon - lon0) * kx), round(-(lat - lat0) * ky))
    return conv


def _clip_lines(pts, lim):
    """Clip a polyline to |x|,|y| <= lim, splitting where it leaves the
    window (Overpass `around:` returns whole ways, which can run many km
    past the site — without splitting, re-entry would draw a chord)."""
    segs, cur = [], []
    for p in pts:
        if abs(p[0]) <= lim and abs(p[1]) <= lim:
            cur.append(p)
        elif cur:
            if len(cur) >= 2:
                segs.append(cur)
            cur = []
    if len(cur) >= 2:
        segs.append(cur)
    return segs


def _decimate(pts, min_m=8.0):
    if len(pts) <= 2:
        return pts
    out = [pts[0]]
    for p in pts[1:-1]:
        dx = p[0] - out[-1][0]
        dy = p[1] - out[-1][1]
        if dx * dx + dy * dy >= min_m * min_m:
            out.append(p)
    out.append(pts[-1])
    return out


def _poly_area(pts):
    a = 0.0
    for i in range(len(pts) - 1):
        a += pts[i][0] * pts[i + 1][1] - pts[i + 1][0] * pts[i][1]
    return abs(a) / 2.0


def _ways_with_geom(elements, want):
    out = []
    for e in elements:
        if e.get("type") != "way" or "geometry" not in e:
            continue
        tags = e.get("tags", {})
        if not want(tags):
            continue
        out.append(e)
    return out


def build_site(site):
    lat, lon = site["lat"], site["lon"]
    conv = _local_xy(lat, lon)
    r_terrain = 2600   # m: rivers/water/rail/roads radius
    r_build = 1400     # m: building footprints radius
    r_creek = 4200     # m: kreken can run further into the hills than the
                       # river/rail/road window that frames the plant itself
    q = (
        '[out:json][timeout:180];('
        f'way["waterway"~"^(river|canal|riverbank)$"](around:{r_terrain},{lat},{lon});'
        f'way["natural"="water"](around:{r_terrain},{lat},{lon});'
        f'way["natural"="coastline"](around:{r_terrain},{lat},{lon});'
        f'way["railway"="rail"](around:{r_terrain},{lat},{lon});'
        f'way["highway"~"^(motorway|trunk|primary|secondary)$"](around:{r_terrain},{lat},{lon});'
        f'way["building"](around:{r_build},{lat},{lon});'
        ');out geom tags;'
    )
    data = overpass(q)
    els = data.get("elements", [])

    # Kreken (MOLGANG-016) are fetched as their OWN call, not folded into
    # the main query above: a wide-radius stream layer over hilly terrain
    # can return far more/heavier geometry than the rest of the site
    # combined, and made the single combined query 504 on Overpass. Split
    # + soft-failing so a slow/unavailable stream layer never costs the
    # rest of the site (rivers/buildings/etc. still ship).
    creek_q = (f'[out:json][timeout:90];'
               f'way["waterway"="stream"](around:{r_creek},{lat},{lon});'
               'out geom tags;')
    creek_data = overpass(creek_q, soft=True) or {"elements": []}
    creek_els = creek_data.get("elements", [])

    def pts_of(e, min_m=8.0):
        return _decimate([conv(g["lat"], g["lon"]) for g in e["geometry"]], min_m)

    clip = r_terrain + 800  # keep lines inside the scene window
    clip_creek = r_creek + 800

    def clipped(e, min_m=8.0):
        return _clip_lines(pts_of(e, min_m), clip)

    def clipped_creek(e, min_m=8.0):
        return _clip_lines(pts_of(e, min_m), clip_creek)

    rivers = []
    for e in _ways_with_geom(els, lambda t: t.get("waterway") in
                             ("river", "canal")):
        for seg in clipped(e):
            rivers.append({"name": e["tags"].get("name", ""),
                           "kind": e["tags"]["waterway"], "pts": seg})
    # Kreken (MOLGANG-016): tributaries feeding the river from the hills,
    # kept as a separate list from rivers[] since gameplay treats them
    # differently (RiverChannel.add_creek() sources, not the routed
    # channel itself). Capped: hilly terrain can carry many mapped streams.
    creeks = []
    for e in _ways_with_geom(creek_els, lambda t: t.get("waterway") == "stream"):
        for seg in clipped_creek(e):
            if len(seg) >= 2:
                creeks.append({"name": e["tags"].get("name", ""), "pts": seg})
    creeks = creeks[:60]
    water = [seg for e in _ways_with_geom(
        els, lambda t: t.get("natural") == "water"
        or t.get("waterway") == "riverbank") for seg in clipped(e)]
    coast = [seg for e in _ways_with_geom(
        els, lambda t: t.get("natural") == "coastline") for seg in clipped(e)]
    rail = [seg for e in _ways_with_geom(
        els, lambda t: t.get("railway") == "rail") for seg in clipped(e)][:140]
    roads = [seg for e in _ways_with_geom(
        els, lambda t: "highway" in t) for seg in clipped(e)][:90]

    builds = []
    for e in _ways_with_geom(els, lambda t: "building" in t):
        p = pts_of(e, 4.0)
        if len(p) < 4:
            continue
        area = _poly_area(p)
        if area < 60:
            continue
        h = e["tags"].get("height") or e["tags"].get("building:height")
        try:
            h = float(str(h).replace("m", "").strip()) if h else None
        except ValueError:
            h = None
        builds.append({"pts": p, "a": round(area), **({"h": h} if h else {})})
    builds.sort(key=lambda b: -b["a"])
    builds = builds[:400]

    # Delta / coast detection with a wider probe when nothing local.
    dist_coast = None
    if coast:
        dist_coast = 0.0
    else:
        probe = overpass(
            f'[out:json][timeout:120];way["natural"="coastline"]'
            f'(around:20000,{lat},{lon});out ids 1;')
        if probe.get("elements"):
            dist_coast = 15.0  # within 20 km, not adjacent
    has_river = any(rv["kind"] == "river" for rv in rivers)
    delta = bool(has_river and dist_coast is not None)

    out = {
        "id": site["id"], "name": site["name"],
        "lat": lat, "lon": lon,
        "radius_m": r_terrain,
        "attribution": ATTRIBUTION,
        "river_names": sorted({rv["name"] for rv in rivers if rv["name"]}),
        "delta": delta,
        "coast_nearby_km": dist_coast,
        "rivers": rivers, "water": water, "coast": coast,
        "rail": rail, "roads": roads, "buildings": builds,
        "creeks": creeks,
    }
    if not builds and not rivers and not water and not coast:
        # OSM has nothing here (thin coverage): do not ship an empty
        # terrain — the page falls back to the nearest detailed site.
        raise RuntimeError("empty terrain (thin OSM coverage)")
    path = os.path.join(DATA, "sites", f"{site['id']}.json")
    with open(path, "w") as fh:
        json.dump(out, fh, separators=(",", ":"))
    kb = os.path.getsize(path) // 1024
    print(f"[site] {site['name'][:44]:46s} bld={len(builds):3d} "
          f"riv={len(rivers):3d} creek={len(creeks):3d} water={len(water):3d} "
          f"coast={len(coast)} delta={delta} {kb} KB")
    return out


def load_index():
    with open(os.path.join(DATA, "index.json")) as fh:
        return json.load(fh)


def curated_matches(index, limit):
    sites, used = [], set()
    for name, lat, lon in CURATED[:limit]:
        best, bd = None, 15.0
        for s in index["sites"]:
            d = haversine_km(lat, lon, s["lat"], s["lon"])
            if d < bd and s["id"] not in used:
                best, bd = s, d
        if best:
            used.add(best["id"])
            sites.append(best)
        else:
            # Not (yet) in the index (name bands may still be pending):
            # trust the curated coordinates and add it as its own entry.
            extra = {"id": f"c{len(sites)}", "name": name,
                     "lat": round(lat, 5), "lon": round(lon, 5)}
            index["sites"].append(extra)
            sites.append(extra)
            print(f"[curated] added {name} at {lat},{lon} (no index match)")
    return sites


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "index"
    if cmd == "index":
        build_index()
    elif cmd == "details":
        limit = int(sys.argv[2]) if len(sys.argv) > 2 else 48
        index = load_index()
        picked = curated_matches(index, limit)
        print(f"[details] fetching terrain for {len(picked)} sites")

        def flush_index():
            # Mark incrementally so an interrupted batch still leaves a
            # usable index (the page filters on `detail`).
            index["detailed"] = sorted(
                {s["id"] for s in index["sites"] if s.get("detail")})
            index["count"] = len(index["sites"])
            with open(os.path.join(DATA, "index.json"), "w") as fh:
                json.dump(index, fh, separators=(",", ":"))

        done = []
        for s in picked:
            try:
                build_site(s)
                done.append(s["id"])
                s["detail"] = True
                flush_index()
            except Exception as exc:  # noqa: BLE001 - keep batch going
                print(f"[fail] {s['name']}: {exc}")
        flush_index()
        print(f"[details] {len(done)} site files written; index updated")
    elif cmd == "site":
        index = load_index()
        by_id = {s["id"]: s for s in index["sites"]}
        for sid in sys.argv[2:]:
            build_site(by_id[sid])
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
