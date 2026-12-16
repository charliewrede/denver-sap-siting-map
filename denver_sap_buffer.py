"""
Denver Syringe Access Program (SAP) siting screen — 1,000 ft buffer analysis.

Rule screened: DRMC Chapter 24, Article V, Sec. 24-157(c) — a qualified needle
exchange / treatment referral program must operate at least 1,000 feet from any
elementary and/or secondary school (one that meets the state compulsory education laws) or
licensed day care center. (Variances: Board of Public Health.)

Second screen (preliminary): zone districts that likely allow a medical/clinic use.
Community Planning & Development (CPD) makes the official call.

Outputs (./docs is the GitHub Pages site; data files live in ./docs/data):
  ../index.html                         interactive map (Leaflet; see web_map.py)
  ../denver_sap_siting_map.png          static overview map
  eligible_areas.geojson                "Candidate areas": outside buffer AND zoning likely fits
  eligible_needs_zoning_review.geojson  "Possible": outside buffer, zoning is case by case
  exclusion_zone_1000ft.geojson         "Off-limits": merged 1,000 ft buffer
  sensitive_sites.csv / .geojson        every school / childcare record used (all sources)
  sensitive_sites_deduplicated.csv      same, with cross-source duplicates merged
  eligible_area_by_council_district.csv acreage summary per council district

Run:  python denver_sap_buffer.py [--refresh]      (--refresh re-downloads all source data)
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import requests
from shapely import make_valid
from shapely.ops import unary_union

from context import load_context
from listings import screen_listings
from web_map import _nice, build_web_map, norm_name

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
SITE = ROOT / "docs"          # GitHub Pages root (served at /)
OUT = SITE / "data"           # downloadable analysis outputs
RAW.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)

BUFFER_FT = 1000
CRS_FT = "EPSG:2232"  # NAD83 / Colorado Central (US survey feet)
WGS84 = "EPSG:4326"

DEN = "https://services1.arcgis.com/zdB7qR0BtYrg0Xpl/arcgis/rest/services"
NCES = "https://services1.arcgis.com/Ua5sjt3LWTPigjyD/arcgis/rest/services"
CDEC = ("https://www.cohealthmaps.dphe.state.co.us/arcgis/rest/services/OPEN_DATA/"
        "cdphe_cdec_licensed_childcare_providers/MapServer/0")

LAYERS = {
    "county":            f"{DEN}/County_Boundary__Area_/FeatureServer/28",
    "council":           f"{DEN}/ODC_ADMN_COUNCILDIST_A/FeatureServer/3",
    "zoning":            f"{DEN}/ODC_ZONE_ZONING_A/FeatureServer/209",
    "den_pub_schools":   f"{DEN}/ODC_EDU_PUBLICSCHOOLS_P/FeatureServer/258",
    "den_pub_campus":    f"{DEN}/ODC_EDU_PUBLICSCHOOLSAREA_A/FeatureServer/259",
    "den_priv_schools":  f"{DEN}/ODC_EDU_NONPUBLICSCHOOLS_P/FeatureServer/256",
    "den_priv_campus":   f"{DEN}/ODC_EDU_NONPUBLICSCHOOLSAREA_A/FeatureServer/257",
    "den_childcare":     f"{DEN}/ODC_BUSN_CHILDCAREFACILITY_P/FeatureServer/24",
    "nces_public":       f"{NCES}/Public_School_Locations_Current/FeatureServer/0",
    "nces_chars":        f"{NCES}/School_Characteristics_Current/FeatureServer/1",
    "nces_private":      f"{NCES}/Private_School_Locations_Current/FeatureServer/0",
    "cdec_childcare":    CDEC,
}

# Site-by-site decisions on records in the school lists
SCHOOL_REVIEW = Path(__file__).resolve().parent / "school_review.csv"

# State-licensed provider types that count as a "childcare center" (not family homes).
CDEC_CENTER_TYPES = {"Child Care Center", "School-Age Child Care Center", "Preschool Program"}

# Existing fixed-site SAPs (from denvergov.org "Substance Use Support" page; verify).
EXISTING_SAPS = [
    {"name": "Harm Reduction Action Center (HRAC)", "address": "112 E 8th Ave, Denver, CO 80203",
     "note": "Fixed site. BPHE granted 1,000 ft variance (Docket #25-11, May 2025)."},
    {"name": "Access Point (Colorado Health Network)", "address": "936 E 18th Ave, Denver, CO 80218",
     "note": "Fixed site per city page; CHN site also lists 6260 E Colfax Ave — confirm."},
]
MOBILE_SAP_NOTE = "Vivent Health – Lifepoint operates a mobile unit (no fixed site)."


# --------------------------------------------------------------------------- download
def fetch_layer(name, url, where="1=1", geometry_bbox=None, refresh=False):
    """Download an ArcGIS REST layer (paginated) to data/raw/<name>.geojson."""
    path = RAW / f"{name}.geojson"
    if path.exists() and not refresh:
        return gpd.read_file(path)
    meta = requests.get(url, params={"f": "json"}, timeout=60).json()
    if "error" in meta:
        raise RuntimeError(f"{name}: layer not reachable at {url}: {meta['error']}")
    page = min(int(meta.get("maxRecordCount", 1000) or 1000), 2000)
    feats, offset = [], 0
    while True:
        params = {"where": where, "outFields": "*", "outSR": 4326, "f": "geojson",
                  "resultOffset": offset, "resultRecordCount": page}
        if geometry_bbox is not None:
            params.update({"geometry": ",".join(map(str, geometry_bbox)),
                           "geometryType": "esriGeometryEnvelope", "inSR": 4326,
                           "spatialRel": "esriSpatialRelIntersects"})
        for attempt in range(3):
            try:
                r = requests.get(f"{url}/query", params=params, timeout=120)
                r.raise_for_status()
                js = r.json()
                if "error" in js:  # ArcGIS reports errors with HTTP 200
                    raise RuntimeError(f"{name}: server error {js['error']}")
                break
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(3)
        batch = js.get("features", [])
        feats.extend(batch)
        if len(batch) < page and not js.get("exceededTransferLimit") and not js.get(
                "properties", {}).get("exceededTransferLimit"):
            break
        if not batch:
            break
        offset += len(batch)
    if not feats:
        raise RuntimeError(f"{name}: query returned 0 features — check the layer URL / filter")
    gj = {"type": "FeatureCollection", "features": feats}
    path.write_text(json.dumps(gj))
    print(f"  downloaded {name}: {len(feats)} features")
    return gpd.read_file(path)


def geocode(address):
    """US Census one-line geocoder (public, no key)."""
    r = requests.get("https://geocoding.geo.census.gov/geocoder/locations/onelineaddress",
                     params={"address": address, "benchmark": "Public_AR_Current", "format": "json"},
                     timeout=30)
    m = r.json()["result"]["addressMatches"]
    if not m:
        return None
    c = m[0]["coordinates"]
    return c["x"], c["y"]


def load_existing_saps(refresh=False):
    path = RAW / "existing_saps.geojson"
    if path.exists() and not refresh:
        return gpd.read_file(path)
    rows = []
    for s in EXISTING_SAPS:
        try:
            xy = geocode(s["address"])
        except Exception as e:  # network trouble
            print(f"  geocode failed for {s['name']}: {e}")
            xy = None
        if xy:
            rows.append({**s, "lon": xy[0], "lat": xy[1]})
        else:
            print(f"  WARNING: could not geocode {s['address']}")
    g = gpd.GeoDataFrame(rows, geometry=gpd.points_from_xy([r["lon"] for r in rows],
                                                           [r["lat"] for r in rows]), crs=WGS84)
    g.to_file(path, driver="GeoJSON")
    return g


# --------------------------------------------------------------------------- zoning
ZONING_USE = Path(__file__).resolve().parent / "zoning_medical_use.csv"


def apply_school_review(sites):
    """Apply the site-by-site review in school_review.csv (see METHODOLOGY section 3).

    DRMC 24-157(c) protects an "elementary and/or secondary school meeting all the requirements
    of the compulsory education laws of the state or a licensed day care center". Records in the
    school lists that are neither are dropped ("remove"); preschools and daycares that hold a
    license are relabelled ("childcare") and stay buffered. Unlisted schools are kept.
    """
    key = lambda d: list(zip(d["name"].str.strip(), d["address"].str.strip(), d["source"]))
    rev = pd.read_csv(SCHOOL_REVIEW, keep_default_na=False)
    rules = dict(zip(key(rev), rev.to_dict("records")))
    sites = sites.copy()
    sites["school_list"] = sites["category"].str.contains("school")
    keys = key(sites)
    stale = set(rules) - {k for k, sch in zip(keys, sites["school_list"]) if sch}
    if stale:
        print(f"  NOTE: {len(stale)} school_review.csv row(s) no longer match the source data: {sorted(stale)}")
    hit = [rules.get(k) if sch else None for k, sch in zip(keys, sites["school_list"])]
    for i, r in zip(sites.index, hit):
        if r and r["new_name"]:
            sites.loc[i, "name"] = r["new_name"]
        if r and r["decision"] == "childcare":
            sites.loc[i, ["category", "grades", "level"]] = ["Childcare center", "", ""]
    # publish every school-list record with its decision, so the review can be checked
    log = sites.loc[sites["school_list"], ["name", "address", "source"]].copy()
    why = [r for r, sch in zip(hit, sites["school_list"]) if sch]
    log["decision"] = [r["decision"] if r else "keep" for r in why]
    log["reason"] = [r["reason"] if r else "Listed as an elementary/secondary school; no evidence it has closed or moved" for r in why]
    log["evidence"] = [r["evidence"] if r else "Source listing" for r in why]
    log.sort_values(["decision", "name"]).to_csv(OUT / "school_review.csv", index=False)
    return sites[[not (r and r["decision"] == "remove") for r in hit]].reset_index(drop=True)


def classify_zoning(z):
    """Does the zoning code allow a "Dental / Medical Office or Clinic" here?

    Looks each district up in zoning_medical_use.csv, transcribed from the use tables of the
    Denver Zoning Code and Former Chapter 59 (see METHODOLOGY section 6.8). A permitted district
    with a recorded waiver or condition drops to "Case by case", because those can remove uses.
    """
    t = pd.read_csv(ZONING_USE, keep_default_na=False).set_index("zone_district")["medical_office"]
    zd = z["ZONE_DISTRICT"].fillna("")
    unknown = sorted(set(zd) - set(t.index) - {""})
    if unknown:
        print(f"  NOTE: zone districts missing from zoning_medical_use.csv (shown as case by case): {unknown}")
    cls = zd.map(t).fillna("Case by case")
    cls[(cls == "Permitted") & has_restriction(z)] = "Case by case"
    return cls


def is_industrial(z):
    """Industrial districts (I-A, I-B and the old I-0/1/2). Industrial mixed use (I-MX) is not included."""
    return z["ZONE_DISTRICT"].fillna("").str.match(r"I-[AB012](?![A-Z0-9])")


def split_by_zone(areas, zones):
    """Cut result areas along zone district lines. One row per connected piece of one district."""
    keys = ["zones", "pud", "restricted"]
    z = zones[keys + ["geometry"]].dissolve(keys, as_index=False)
    # a few source zoning polygons overlap by slivers: give each spot to one district only
    used, geoms = None, []
    for g in z.geometry:
        geoms.append(make_valid(g) if used is None else make_valid(g.difference(used)))
        used = geoms[-1] if used is None else used.union(geoms[-1])
    z["geometry"] = geoms
    out = gpd.overlay(areas.drop(columns="acres"), z, how="intersection", keep_geom_type=True)
    attrs = [c for c in out.columns if c != "geometry"]
    out = out.dissolve(attrs, as_index=False).explode(index_parts=False)
    out = out[out.area > 100]
    out["acres"] = (out.area / 43560).round(2)
    return out.reset_index(drop=True)


def has_restriction(z):
    """True where the city's zoning layer records a waiver or condition on the property."""
    return z["WAIVERS"].notna() | z["CONDITIONS"].notna()


# --------------------------------------------------------------------------- main
def main(refresh=False):
    print("Downloading / loading data …")
    county_all = fetch_layer("county", LAYERS["county"], refresh=refresh)
    denver = county_all[county_all["COUNTY"] == "Denver"].to_crs(CRS_FT)
    denver = gpd.GeoDataFrame(geometry=[denver.union_all()], crs=CRS_FT)
    denver_geom = make_valid(denver.geometry.iloc[0]).buffer(0)

    # sensitive sites outside Denver within 1,000 ft still constrain Denver land
    reach = denver.buffer(BUFFER_FT).iloc[0]
    bbox = gpd.GeoSeries([reach], crs=CRS_FT).to_crs(WGS84).total_bounds  # minx,miny,maxx,maxy

    council = fetch_layer("council", LAYERS["council"], refresh=refresh).to_crs(CRS_FT)
    zoning = fetch_layer("zoning", LAYERS["zoning"], refresh=refresh).to_crs(CRS_FT)
    den_pub = fetch_layer("den_pub_schools", LAYERS["den_pub_schools"], refresh=refresh).to_crs(CRS_FT)
    den_priv = fetch_layer("den_priv_schools", LAYERS["den_priv_schools"], refresh=refresh).to_crs(CRS_FT)
    pub_campus = fetch_layer("den_pub_campus", LAYERS["den_pub_campus"], refresh=refresh).to_crs(CRS_FT)
    priv_campus = fetch_layer("den_priv_campus", LAYERS["den_priv_campus"], refresh=refresh).to_crs(CRS_FT)
    den_cc = fetch_layer("den_childcare", LAYERS["den_childcare"], refresh=refresh).to_crs(CRS_FT)
    nces_pub = fetch_layer("nces_public", LAYERS["nces_public"], geometry_bbox=bbox, refresh=refresh).to_crs(CRS_FT)
    # grade spans (Denver, Adams, Arapahoe, Jefferson counties) -> elementary vs secondary
    chars = fetch_layer("nces_chars", LAYERS["nces_chars"],
                        where="CNTY IN ('08031','08001','08005','08059')", refresh=refresh)
    chars = pd.DataFrame(chars.drop(columns="geometry"))[["NCESSCH", "GSLO", "GSHI", "SCHOOL_LEVEL"]]
    nces_pub = nces_pub.merge(chars, on="NCESSCH", how="left")
    lo_order = ["PK", "KG", "01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12"]
    def _span(r):
        lo, hi = r.get("GSLO"), r.get("GSHI")
        if not isinstance(lo, str) or lo not in lo_order or hi not in lo_order:
            return pd.Series({"grades": "", "level": ""})
        serves_k5 = lo_order.index(lo) <= lo_order.index("05") and lo_order.index(hi) >= lo_order.index("KG")
        g = lambda x: x.lstrip("0") if x not in ("PK", "KG") else x
        return pd.Series({"grades": f"{g(lo)}–{g(hi)}", "level": "Elementary" if serves_k5 else "Secondary"})
    nces_pub[["grades", "level"]] = nces_pub.apply(_span, axis=1)
    nces_priv = fetch_layer("nces_private", LAYERS["nces_private"], geometry_bbox=bbox, refresh=refresh).to_crs(CRS_FT)
    cdec = fetch_layer("cdec_childcare", LAYERS["cdec_childcare"], geometry_bbox=bbox, refresh=refresh).to_crs(CRS_FT)
    saps = load_existing_saps(refresh=refresh).to_crs(CRS_FT)
    for g in (council, zoning, pub_campus, priv_campus):
        g["geometry"] = g.geometry.make_valid().buffer(0)

    # ---------------- assemble sensitive sites (points)
    def pts(gdf, name_col, addr_col, category, source):
        g = gdf[gdf.geometry.notna() & ~gdf.geometry.is_empty].copy()
        return gpd.GeoDataFrame({
            "name": g[name_col].fillna("(unnamed)") if name_col in g else "(unnamed)",
            "address": g[addr_col].fillna("") if addr_col in g else "",
            "category": category, "source": source,
            "grades": g["grades"] if "grades" in g else "",
            "level": g["level"] if "level" in g else ""}, geometry=g.geometry, crs=CRS_FT)

    # Denver's own public-school layer contains admin sites / blanks: keep it only as a
    # supplement for named, non-administrative entries; NCES is the primary public list.
    admin_words = r"PURCHASING|ADMIN|WAREHOUSE|FACILIT|TRANSPORT|SERVICES? CENTER|AUXILIARY|EDUCATIONAL SERVICES|OFFICE|MAINTENANCE|FOOD SERV"
    den_pub_ok = den_pub[den_pub["SCHOOL_NAME"].notna() &
                         ~den_pub["SCHOOL_NAME"].str.upper().str.contains(admin_words, regex=True, na=False)].copy()
    # grade span for city-layer schools: match NCES by normalized name, else infer from the name
    nmap = {}
    for _, r in nces_pub[nces_pub["grades"] != ""].iterrows():
        nmap.setdefault(norm_name(r["NAME"]), (r["grades"], r["level"]))
    def _lvl(name):
        hit = nmap.get(norm_name(name))
        if hit:
            return pd.Series({"grades": hit[0], "level": hit[1]})
        u = name.upper()
        if re.search(r"ELEMENTARY|ECE-8|K-8|PK-8|PRIMARY|GRAMMAR|\bECE\b|EARLY EDUCATION", u):
            return pd.Series({"grades": "", "level": "Elementary"})
        if re.search(r"HIGH|MIDDLE|COLLEGIATE|6-12", u):
            return pd.Series({"grades": "", "level": "Secondary"})
        return pd.Series({"grades": "", "level": ""})
    den_pub_ok[["grades", "level"]] = den_pub_ok["SCHOOL_NAME"].apply(_lvl)

    # CDEC records: centers only; the 'Shape' geometry is the provider location
    cdec_c = cdec[cdec["PROVIDER_SERVICE_TYPE"].isin(CDEC_CENTER_TYPES)]
    cdec_homes = cdec[cdec["PROVIDER_SERVICE_TYPE"].str.contains("Home", na=False)]
    # licensed centers only: active Denver license (+ every CDEC state-licensed center above)
    den_cc_centers = den_cc[(den_cc["LIC_TYPE"] == "CHILD CARE") &
                            (den_cc["LIC_STATUS"] == "LICENSE ISSUED - ACTIVE")]
    den_cc_homes = den_cc[den_cc["LIC_TYPE"] == "CHILD CARE HOME"]

    sites = pd.concat([
        pts(nces_pub, "NAME", "STREET", "Public school (K-12)", "NCES EDGE public"),
        pts(nces_priv, "NAME", "STREET", "Private school", "NCES EDGE private"),
        pts(den_pub_ok, "SCHOOL_NAME", "ADDRESS_LINE1", "Public school (K-12)", "Denver ODC public schools"),
        pts(den_priv, "SCHOOL_NAME", "ADDRESS_LINE1", "Private school", "Denver ODC non-public schools"),
        pts(den_cc_centers, "BUS_PROF_NAME", "FULL_ADDRESS", "Childcare center", "Denver ODC child care licenses"),
        pts(cdec_c, "PROVIDER_NAME", "STREET_ADDRESS", "Childcare center", "CDEC licensed providers"),
    ], ignore_index=True)
    sites = gpd.GeoDataFrame(sites, crs=CRS_FT)
    sites = sites[sites.distance(denver_geom) <= BUFFER_FT].reset_index(drop=True)
    sites = apply_school_review(sites)
    sites["inside_denver"] = sites.within(denver_geom)

    homes = pd.concat([
        pts(den_cc_homes, "BUS_PROF_NAME", "FULL_ADDRESS", "Family child care home", "Denver ODC"),
        pts(cdec_homes, "PROVIDER_NAME", "STREET_ADDRESS", "Family child care home", "CDEC"),
    ], ignore_index=True)
    homes = gpd.GeoDataFrame(homes, crs=CRS_FT)
    homes = homes[homes.within(denver_geom)]

    # school campus polygons that hold a school point (filters out admin parcels)
    campus = pd.concat([pub_campus, priv_campus], ignore_index=True)[["geometry"]]
    campus = gpd.GeoDataFrame(campus, crs=CRS_FT)
    school_pts = sites[sites["school_list"]]  # incl. licensed preschools on a mapped campus
    campus = campus[campus.geometry.apply(
        lambda g: school_pts.distance(g).min() <= 100 if g is not None else False)]
    print(f"Sensitive sites: {len(sites)} points ({sites.category.value_counts().to_dict()}), "
          f"{len(campus)} school campus polygons; {len(homes)} family homes (not buffered)")

    # ---------------- buffer + eligibility
    sources = pd.concat([sites[["geometry"]], campus[["geometry"]]], ignore_index=True)
    exclusion = make_valid(sources.buffer(BUFFER_FT).union_all().intersection(denver_geom))
    outside = make_valid(denver_geom.difference(exclusion))

    zoning["medical_class"] = classify_zoning(zoning)
    zoning["restricted"] = has_restriction(zoning).astype(int)
    pd.read_csv(ZONING_USE, keep_default_na=False).to_csv(OUT / "zoning_medical_use.csv", index=False)
    zl = zoning[zoning["medical_class"] != "Not permitted"].to_crs(WGS84)
    zl["geometry"] = zl.geometry.make_valid()
    zl[["ZONE_DISTRICT", "medical_class", "restricted", "geometry"]].to_file(
        OUT / "medical_office_zoning.geojson", driver="GeoJSON")
    z_likely = zoning[zoning["medical_class"] == "Permitted"].union_all()
    z_review = zoning[zoning["medical_class"] == "Case by case"].union_all()
    eligible = make_valid(outside.intersection(make_valid(z_likely)))
    review = make_valid(outside.intersection(make_valid(z_review)).difference(eligible))
    # industrial land is a candidate too, but is kept separate so the map can shade it differently
    z_ind = zoning[(zoning["medical_class"] == "Permitted") & is_industrial(zoning)].union_all()
    industrial = make_valid(eligible.intersection(make_valid(z_ind)))

    def to_gdf(geom, label):
        g = gpd.GeoDataFrame({"label": [label]}, geometry=[geom], crs=CRS_FT).explode(index_parts=False)
        g = g[g.geometry.geom_type.isin(["Polygon", "MultiPolygon"])]
        g = g[g.area > 2500]  # drop slivers < ~50x50 ft
        g["acres"] = (g.area / 43560).round(2)
        return g.reset_index(drop=True)

    excl_g = to_gdf(exclusion, "Within 1,000 ft of school / childcare center")
    label = "Outside buffer + medical office permitted by zoning code"
    elig_g = pd.concat([to_gdf(make_valid(eligible.difference(industrial)), label).assign(industrial=0),
                        to_gdf(industrial, label + " (industrial district)").assign(industrial=1)],
                       ignore_index=True)
    rev_g = to_gdf(review, "Outside buffer + medical office case by case")

    # split each area by zone district, so every polygon has one kind of zoning to describe
    # (neighboring PUDs stay separate: each one has its own rules)
    zk = zoning[["ZONE_DISTRICT", "PUD_NUM", "medical_class", "restricted", "geometry"]].copy()
    zk["zones"] = zk["ZONE_DISTRICT"].fillna("—")
    zk["pud"] = zk["PUD_NUM"].where(zk["zones"] == "PUD").fillna("").astype(str)
    elig_g = split_by_zone(elig_g, zk[zk.medical_class == "Permitted"])
    rev_g = split_by_zone(rev_g, zk[zk.medical_class == "Case by case"])

    # council-district attribution
    council = council[council["DIST_NUM"].notna()]  # drop the 2 citywide at-large seats
    council = council[["DIST_NUM", "DIST_REP", "geometry"]].copy()
    council["DIST_NUM"] = council["DIST_NUM"].astype(int)
    for g in (elig_g, rev_g):
        rp = g.copy()
        rp["geometry"] = g.representative_point()
        j = gpd.sjoin(rp, council, how="left", predicate="within")
        g["council_district"] = j["DIST_NUM"].values
        g["council_rep"] = j["DIST_REP"].values

    rows = []
    for _, d in council.sort_values("DIST_NUM").iterrows():
        dg = d.geometry
        rows.append({
            "council_district": d.DIST_NUM, "council_rep": d.DIST_REP,
            "district_acres": round(dg.area / 43560, 1),
            "excluded_acres": round(dg.intersection(exclusion).area / 43560, 1),
            "eligible_likely_medical_acres": round(dg.intersection(eligible).area / 43560, 1),
            "eligible_industrial_acres": round(dg.intersection(industrial).area / 43560, 1),
            "eligible_needs_review_acres": round(dg.intersection(review).area / 43560, 1),
            "sensitive_sites": int(sites.within(dg).sum()),
            "existing_fixed_saps": int(saps.within(dg).sum()),
        })
    by_dist = pd.DataFrame(rows)
    by_dist["pct_eligible_likely"] = (100 * by_dist.eligible_likely_medical_acres /
                                      by_dist.district_acres).round(1)
    by_dist.to_csv(OUT / "eligible_area_by_council_district.csv", index=False)

    # distance from each eligible polygon to nearest existing fixed SAP (service overlap)
    if len(saps):
        for g in (elig_g, rev_g):
            g["mi_to_nearest_existing_sap"] = g.geometry.apply(
                lambda p: round(saps.distance(p).min() / 5280, 2))

    # ---------------- write outputs
    for g, f in [(excl_g, "exclusion_zone_1000ft"), (elig_g, "eligible_areas"),
                 (rev_g, "eligible_needs_zoning_review")]:
        w = g.to_crs(WGS84)
        # reprojection can introduce tiny self-intersections: repair, keep polygon parts only
        w["geometry"] = w.geometry.make_valid().apply(
            lambda x: x if x.geom_type in ("Polygon", "MultiPolygon") else
            unary_union([p for p in getattr(x, "geoms", [x]) if p.geom_type in ("Polygon", "MultiPolygon")]))
        assert w.is_valid.all(), f"{f}: invalid geometry after repair"
        w.to_file(OUT / f"{f}.geojson", driver="GeoJSON")
    sites_w = sites.to_crs(WGS84)
    sites_w.to_file(OUT / "sensitive_sites.geojson", driver="GeoJSON")
    sites_w.assign(lon=sites_w.geometry.x, lat=sites_w.geometry.y).drop(columns="geometry") \
        .to_csv(OUT / "sensitive_sites.csv", index=False)

    ctx = load_context(fetch_layer, CRS_FT, denver_geom, _nice, refresh=refresh)
    props = screen_listings(RAW, eligible, review, exclusion, elig_g, rev_g, council, saps,
                            ctx["rail"], ctx["bus"], refresh=refresh)
    props.drop(columns="geometry").to_csv(OUT / "property_listings.csv", index=False)
    print("Property listings:", props.groupby(["tier", "deal"]).size().to_dict())

    tot = denver_geom.area / 43560
    print(f"\nDenver total: {tot:,.0f} ac | excluded: {excl_g.acres.sum():,.0f} ac "
          f"| eligible (medical office permitted): {elig_g.acres.sum():,.0f} ac "
          f"(industrial {elig_g.loc[elig_g.industrial == 1, 'acres'].sum():,.0f}) "
          f"| needs zoning review: {rev_g.acres.sum():,.0f} ac")
    print(by_dist.to_string(index=False))

    build_static(denver, council, excl_g, elig_g, rev_g, sites, saps)
    build_web_map(SITE / "index.html", denver, council, zoning, excl_g, elig_g, rev_g,
                  sites, campus, homes, saps, by_dist, BUFFER_FT, MOBILE_SAP_NOTE, props, ctx)
    print(f"\nWrote site to {SITE} (map: index.html, data: data/)")


# --------------------------------------------------------------------------- static map
def build_static(denver, council, excl, elig, rev, sites, saps):
    # crop out DIA panhandle for readability: show main city body
    fig, ax = plt.subplots(figsize=(12, 11))
    denver.plot(ax=ax, color="#f2f2f2", edgecolor="#333", linewidth=1)
    rev.plot(ax=ax, color="#f2c14e", alpha=0.75, linewidth=0)
    elig[elig.industrial == 0].plot(ax=ax, color="#2a9d55", alpha=0.85, linewidth=0)
    elig[elig.industrial == 1].plot(ax=ax, color="#3aa7dc", alpha=0.85, linewidth=0)
    excl.plot(ax=ax, color="#d64545", alpha=0.35, linewidth=0)
    council.boundary.plot(ax=ax, color="#3b3b98", linewidth=1.2)
    for _, r in council.iterrows():
        p = r.geometry.representative_point()
        ax.annotate(str(int(r.DIST_NUM)), (p.x, p.y), ha="center", fontsize=13, weight="bold",
                    color="#3b3b98", bbox=dict(boxstyle="circle", fc="white", ec="#3b3b98", alpha=.85))
    sites.plot(ax=ax, markersize=3, color="#7a0000")
    if len(saps):
        saps.plot(ax=ax, marker="*", markersize=260, color="#6a1b9a", edgecolor="white", zorder=5)
    main = council.total_bounds
    ax.set_xlim(main[0] - 2000, min(main[2], 3205000) + 2000)
    ax.set_ylim(main[1] - 2000, min(main[3], 1735000) + 2000)
    from matplotlib.patches import Patch
    from matplotlib.lines import Line2D
    ax.legend(handles=[
        Patch(color="#d64545", alpha=.35, label="Off-limits: within 1,000 ft of a school/childcare center"),
        Patch(color="#2a9d55", label="Candidate area: clear of 1,000 ft + zoned for medical office"),
        Patch(color="#3aa7dc", label="Candidate area on industrial land (I-A, I-B)"),
        Patch(color="#f2c14e", label="Possible: clear of 1,000 ft, zoning is case by case"),
        Patch(facecolor="#f2f2f2", edgecolor="#999", label="Unshaded: clear of 1,000 ft, wrong zoning"),
        Line2D([], [], color="#3b3b98", label="City Council district"),
        Line2D([], [], marker="*", ls="", color="#6a1b9a", ms=14, label="Existing syringe program"),
    ], loc="upper left", fontsize=10, framealpha=.95)
    ax.set_title("Denver Harm Reduction Map — 1,000 ft from schools & childcare centers\n"
                 "(DIA area cropped; preliminary — zoning and distances subject to CPD verification)",
                 fontsize=13)
    ax.set_axis_off()
    fig.tight_layout()
    fig.savefig(SITE / "denver_sap_siting_map.png", dpi=170)
    plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="re-download all source data")
    main(**vars(ap.parse_args()))
