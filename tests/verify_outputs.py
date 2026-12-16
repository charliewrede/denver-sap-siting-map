"""
Independent verification of the analysis outputs.

Checks
  1. Every cached source layer matches the record count the live server reports
     (skip with --offline).
  2. Exported polygons are valid, non-overlapping, and inside Denver.
  3. 3,000 random points: "within 1,000 ft" in the exported exclusion zone agrees with a
     brute-force nearest-distance calculation against every school/childcare source.
  4. The same points: candidate / possible membership agrees with re-applying the zoning
     classification to the raw zoning layer.

Run from the repo root after `python denver_sap_buffer.py`:
    python tests/verify_outputs.py [--offline]
Exit code 0 = all checks passed.
"""
import argparse
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import requests
from shapely import STRtree, make_valid
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import denver_sap_buffer as m  # noqa: E402

F = m.CRS_FT
DATA = ROOT / "docs" / "data"
RAW = ROOT / "data" / "raw"
failures = []


def check(ok, msg):
    print(("PASS  " if ok else "FAIL  ") + msg)
    if not ok:
        failures.append(msg)


def load(name):
    g = gpd.read_file(DATA / f"{name}.geojson")
    return g


def server_counts():
    den = gpd.read_file(RAW / "county.geojson")
    den = make_valid(den[den.COUNTY == "Denver"].to_crs(F).union_all()).buffer(0)
    bbox = gpd.GeoSeries([den.buffer(m.BUFFER_FT)], crs=F).to_crs(m.WGS84).total_bounds
    spatial = {"nces_public", "nces_private", "cdec_childcare"}
    where = {"nces_chars": "CNTY IN ('08031','08001','08005','08059')"}
    for name, url in m.LAYERS.items():
        p = {"where": where.get(name, "1=1"), "returnCountOnly": "true", "f": "json"}
        if name in spatial:
            p.update({"geometry": ",".join(map(str, bbox)), "geometryType": "esriGeometryEnvelope",
                      "inSR": 4326, "spatialRel": "esriSpatialRelIntersects"})
        srv = requests.get(url + "/query", params=p, timeout=60).json().get("count")
        local = len(gpd.read_file(RAW / f"{name}.geojson"))
        check(srv == local, f"download complete: {name} (server {srv}, local {local})")


def main(offline):
    if not offline:
        server_counts()

    den = gpd.read_file(RAW / "county.geojson")
    den = make_valid(den[den.COUNTY == "Denver"].to_crs(F).union_all()).buffer(0)

    layers = {}
    for name in ("exclusion_zone_1000ft", "eligible_areas", "eligible_needs_zoning_review"):
        g = load(name)
        check(g.is_valid.all(), f"{name}: all {len(g)} polygons valid")
        layers[name] = g.to_crs(F).geometry.make_valid().buffer(0).union_all()
    ex, el, rv = (layers[k] for k in ("exclusion_zone_1000ft", "eligible_areas",
                                      "eligible_needs_zoning_review"))
    ac = lambda g: g.area / 43560
    check(ac(el.intersection(ex)) < 0.01, "candidate areas do not overlap the exclusion zone")
    check(ac(rv.intersection(ex)) < 0.01, "possible areas do not overlap the exclusion zone")
    check(ac(el.intersection(rv)) < 0.01, "candidate and possible areas do not overlap")
    check(ac(ex.union(el).union(rv).difference(den.buffer(5))) < 0.01, "all areas lie inside Denver")

    # every polygon embedded in the web page must be valid (browsers hit-test invalid rings
    # inconsistently), and web layers must not overlap beyond simplification slivers
    import json
    from shapely.geometry import shape
    html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    D, _ = json.JSONDecoder().raw_decode(html[html.index("const D = ") + len("const D = "):])
    web = {}
    for key in ("denver", "exclusion", "eligible", "review", "zoning", "campus", "council"):
        geoms = [shape(f["geometry"]) for f in D[key]["features"]]
        nbad = sum(not g.is_valid for g in geoms)
        check(nbad == 0, f"web layer '{key}': {len(geoms)} features, {nbad} invalid")
        web[key] = gpd.GeoSeries(geoms, crs=m.WGS84).to_crs(F).union_all()
    for a, b in (("eligible", "review"), ("eligible", "exclusion"), ("review", "exclusion")):
        ov = web[a].intersection(web[b]).area / 43560
        check(ov < 0.05, f"web layers {a}/{b} do not overlap ({ov:.3f} ac shared)")

    # rebuild the buffer sources exactly as the pipeline does
    sites = gpd.read_file(DATA / "sensitive_sites.geojson").to_crs(F)
    camp = pd.concat([gpd.read_file(RAW / "den_pub_campus.geojson"),
                      gpd.read_file(RAW / "den_priv_campus.geojson")]).to_crs(F)
    camp["geometry"] = camp.geometry.make_valid().buffer(0)
    sch = sites[sites.school_list.astype(bool)]
    camp = camp[camp.geometry.apply(lambda g: g is not None and sch.distance(g).min() <= 100)]
    src = list(sites.geometry) + list(camp.geometry)
    tree = STRtree(src)

    # the site-by-site school review was applied
    rev = pd.read_csv(m.SCHOOL_REVIEW, keep_default_na=False)
    have = set(zip(sites.name.str.strip(), sites.address.str.strip(), sites.source))
    gone = rev[rev.decision == "remove"]
    left = [r["name"] for _, r in gone.iterrows() if (r["name"], r["address"].strip(), r["source"]) in have]
    check(not left, f"all {len(gone)} removed school records are absent from the buffer sources {left or ''}")

    rng = np.random.default_rng(42)
    minx, miny, maxx, maxy = den.bounds
    pts = []
    while len(pts) < 3000:
        p = Point(rng.uniform(minx, maxx), rng.uniform(miny, maxy))
        if den.contains(p):
            pts.append(p)

    zoning = gpd.read_file(RAW / "zoning.geojson").to_crs(F)
    zoning["geometry"] = zoning.geometry.make_valid().buffer(0)
    zoning["cls"] = m.classify_zoning(zoning)
    table = pd.read_csv(m.ZONING_USE, keep_default_na=False)
    missing = set(zoning.ZONE_DISTRICT.dropna()) - set(table.zone_district)
    check(not missing, f"every zone district has a medical-office rule and citation {missing or ''}")
    check((table.citation != "").all(), f"all {len(table)} zoning rules carry a citation")
    check((table.zone_type != "").all(), f"every zone district has a type for the map filter ({table.zone_type.nunique()} types)")
    check((table.zone_description.str.len() > 10).all() and (table.zone_name != "").all(),
          f"all {len(table)} zone districts have a plain-language name and description")
    for name in ("eligible_areas", "eligible_needs_zoning_review"):
        g = load(name).to_crs(F)
        one = gpd.sjoin(g.assign(geometry=g.representative_point()), zoning[["ZONE_DISTRICT", "geometry"]],
                        predicate="within")
        off = int((one.groupby(level=0).apply(lambda d: d.zones.iloc[0] not in set(d.ZONE_DISTRICT))).sum())
        check(one.index.nunique() == len(g) and off == 0,
              f"{name}: each of {len(g)} polygons lies in the one zone district it describes ({off} wrong)")
    eg = load("eligible_areas").to_crs(F)
    zi = zoning[(zoning.cls == "Permitted") & m.is_industrial(zoning)].union_all()
    rp = eg.representative_point()
    bad = int((rp.within(zi.buffer(0.5)) != (eg.industrial == 1)).sum())
    check(bad == 0, f"industrial flag matches the zoning layer on all {len(eg)} candidate polygons ({bad} wrong)")
    ps = pd.read_csv(DATA / "property_listings.csv")
    sp = gpd.GeoSeries(gpd.points_from_xy(ps.lon, ps.lat), crs=4326).to_crs(F)
    src_d = np.array([p.distance(src[tree.nearest(p)]) for p in sp])
    el_u, rv_u = (load(n).to_crs(F).geometry.make_valid().buffer(0).union_all() for n in ("eligible_areas", "eligible_needs_zoning_review"))
    ok = [p.within(el_u if t == "candidate" else rv_u) for p, t in zip(sp, ps.tier)]
    check((src_d > m.BUFFER_FT).all() and all(ok),
          f"all {len(ps)} listings are in the tier they claim and over 1,000 ft from every school or center (closest {src_d.min():,.0f} ft)")
    pg = gpd.GeoDataFrame(geometry=pts, crs=F)
    j = gpd.sjoin(pg, zoning[["cls", "geometry"]], how="left", predicate="within")
    j = j[~j.index.duplicated()]

    buf_bad = el_bad = rv_bad = skipped = 0
    for i, p in enumerate(pts):
        d = p.distance(src[tree.nearest(p)])
        if abs(d - m.BUFFER_FT) < 3:        # too close to the line to judge
            skipped += 1
            continue
        in_ex = ex.contains(p)
        buf_bad += (d < m.BUFFER_FT) != in_ex
        cls = j.iloc[i]["cls"]
        el_bad += ((not in_ex) and cls == "Permitted") != el.contains(p)
        rv_bad += ((not in_ex) and cls == "Case by case") != rv.contains(p)
    n = len(pts) - skipped
    check(buf_bad == 0, f"buffer agrees with brute-force distance at {n} random points ({buf_bad} mismatches)")
    check(el_bad == 0, f"candidate areas agree with zoning re-classification ({el_bad} mismatches)")
    check(rv_bad == 0, f"possible areas agree with zoning re-classification ({rv_bad} mismatches)")

    print(f"\n{'ALL CHECKS PASSED' if not failures else f'{len(failures)} CHECK(S) FAILED'}")
    return 0 if not failures else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="skip live server count checks")
    sys.exit(main(ap.parse_args().offline))
