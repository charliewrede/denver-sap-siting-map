"""
Builds the interactive web map (Leaflet + Turf) for the Denver SAP siting screen.

All analysis happens in denver_sap_buffer.py; this module only packages the results
as compact GeoJSON and injects them into templates/map_template.html, producing a single
self-contained HTML file that works when opened straight from disk.
"""
import json
import re
from datetime import date
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely
import shapely.geometry
import shapely.ops

WGS84 = "EPSG:4326"
TEMPLATE = Path(__file__).resolve().parent / "templates" / "map_template.html"
REPO_URL = "https://github.com/charliewrede/denver-sap-siting-map"
SITE_URL = "https://charliewrede.github.io/denver-sap-siting-map/"


# --------------------------------------------------------------------------- helpers
def _round_coords(obj, nd=6):
    if isinstance(obj, float):
        return round(obj, nd)
    if isinstance(obj, (list, tuple)):
        return [_round_coords(o, nd) for o in obj]
    return obj


def _polygonal(geom):
    """Keep only the polygon parts of a (possibly mixed) geometry."""
    if geom is None or geom.is_empty or geom.geom_type in ("Polygon", "MultiPolygon"):
        return geom
    parts = [p for p in getattr(geom, "geoms", []) if p.geom_type in ("Polygon", "MultiPolygon")]
    return shapely.ops.unary_union(parts) if parts else shapely.geometry.Polygon()


def _snap(geom, grid):
    """set_precision, repairing first; retries on a buffer(0) copy if GEOS rejects it."""
    for cand in (geom, geom.buffer(0)):
        try:
            return shapely.set_precision(cand, grid)
        except shapely.errors.GEOSException:
            continue
    return shapely.set_precision(geom.buffer(grid / 10).buffer(-grid / 10), grid)


def to_geojson(gdf, props, simplify_ft=0, nd=6):
    """Projected (ft) GeoDataFrame -> compact WGS84 GeoJSON dict."""
    g = gdf.copy()
    if simplify_ft:
        g["geometry"] = g.geometry.simplify(simplify_ft, preserve_topology=True)
    g = g[~g.geometry.is_empty & g.geometry.notna()].to_crs(WGS84)
    # Snap to the output grid (10^-nd degrees) with a validity-preserving algorithm. Plain
    # rounding can collapse tiny rings into degenerate ones, which browsers then hit-test
    # inconsistently. Then repair and keep only parts of the original dimension.
    g["geometry"] = [_snap(geom, 10 ** -nd) for geom in g.geometry.make_valid()]
    if g.geom_type.isin(["Polygon", "MultiPolygon"]).any():
        g["geometry"] = g.geometry.make_valid().apply(_polygonal)
    g = g[~g.geometry.is_empty & g.geometry.notna()]
    assert g.is_valid.all(), "invalid geometry in web export"
    feats = []
    for _, r in g.iterrows():
        geom = r.geometry.__geo_interface__
        feats.append({
            "type": "Feature",
            "properties": {k: (None if pd.isna(r[k]) else
                               (int(r[k]) if hasattr(r[k], "item") and float(r[k]).is_integer()
                                else (r[k].item() if hasattr(r[k], "item") else r[k])))
                           for k in props},
            "geometry": {"type": geom["type"], "coordinates": _round_coords(geom["coordinates"], nd)},
        })
    return {"type": "FeatureCollection", "features": feats}


def norm_name(n):
    """Normalize a school name for matching across sources."""
    n = re.sub(r"[^a-z0-9 ]", " ", str(n).lower())
    n = re.sub(r"\b(school|the|of|at|and|denver|dps)\b", " ", n)
    return re.sub(r"\s+", " ", n).strip()


def _nice(name):
    """Title-case ALL-CAPS names while leaving mixed-case names alone."""
    if not isinstance(name, str) or not name.strip():
        return "(unnamed)"
    name = re.sub(r"\s+", " ", name.strip())
    if name.isupper():
        name = name.title()
        name = re.sub(r"\b(Dps|Ece|Ymca|Kipp|Stem|Ccc|Llc|Pk|K-8|Hs|Ms|Es)\b",
                      lambda m: m.group(0).upper(), name)
    return name


def dedupe_sites(sites, tol_ft=150):
    """Merge points of the same broad type within tol_ft (same place in 2 source lists)."""
    s = sites.copy()
    s["group"] = s["category"].map(lambda c: "school" if "school" in c else "childcare")
    out = []
    for grp, g in s.groupby("group"):
        blobs = gpd.GeoDataFrame(geometry=[g.buffer(tol_ft / 2).union_all()], crs=g.crs) \
            .explode(index_parts=False).reset_index(drop=True)
        blobs["cluster"] = blobs.index
        j = gpd.sjoin(g, blobs, how="left", predicate="within")
        if grp == "school":
            # also merge same-named schools from different source lists up to 2,000 ft apart
            j["nn"] = j["name"].map(norm_name)
            parent = {c: c for c in j["cluster"].unique()}
            def find(c):
                while parent[c] != c:
                    parent[c] = parent[parent[c]]; c = parent[c]
                return c
            for nn, grpn in j[j["nn"].str.len() > 3].groupby("nn"):
                cl = grpn["cluster"].unique()
                for a in cl[1:]:
                    pa = grpn[grpn.cluster == cl[0]].geometry.iloc[0]
                    pb = grpn[grpn.cluster == a].geometry.iloc[0]
                    if pa.distance(pb) <= 2000:
                        parent[find(a)] = find(cl[0])
            j["cluster"] = j["cluster"].map(find)
        for _, c in j.groupby("cluster"):
            names = list(dict.fromkeys(_nice(n) for n in c["name"]))
            names = [n for n in names if n != "(unnamed)"] or ["(unnamed)"]
            cats = c["category"].tolist()
            cat = ("Public school (K-12)" if "Public school (K-12)" in cats else
                   "Private school" if "Private school" in cats else "Childcare center")
            addr = next((a for a in c["address"] if isinstance(a, str) and a.strip()), "")
            grades = next((x for x in c.get("grades", []) if isinstance(x, str) and x), "")
            level = next((x for x in c.get("level", []) if isinstance(x, str) and x), "")
            # prefer the NCES record's location/name (authoritative), else first
            c = c.sort_values("source", key=lambda s: ~s.str.startswith("NCES"))
            names = list(dict.fromkeys(_nice(n) for n in c["name"]))
            names = [n for n in names if n != "(unnamed)"] or ["(unnamed)"]
            out.append({"name": names[0], "aka": "; ".join(names[1:4]),
                        "category": cat, "address": _nice(addr),
                        "sources": "; ".join(sorted(set(c["source"]))),
                        "inside_denver": bool(c["inside_denver"].any()),
                        "grades": grades, "level": level,
                        "geometry": c.geometry.iloc[0]})
    return gpd.GeoDataFrame(out, crs=sites.crs)


# --------------------------------------------------------------------------- build
def build_web_map(out_path, denver, council, zoning, excl, elig, rev, sites, campus,
                  homes, saps, by_dist, buffer_ft, mobile_note, props, ctx):
    sites_d = dedupe_sites(sites)
    sites_d.drop(columns="geometry").assign(
        lon=sites_d.to_crs(WGS84).geometry.x, lat=sites_d.to_crs(WGS84).geometry.y
    ).to_csv(Path(out_path).parent / "data" / "sensitive_sites_deduplicated.csv", index=False)

    homes_d = homes.copy()
    homes_d["name"] = homes_d["name"].map(_nice)
    homes_d["address"] = homes_d["address"].map(_nice)

    # label each campus polygon with the nearest school's name
    camp = campus.copy()
    sch = sites_d.reset_index(drop=True)  # schools, or a licensed preschool on its own campus
    camp["name"] = camp.geometry.apply(lambda g: sch.loc[sch.distance(g).idxmin(), "name"])

    council_j = council.merge(by_dist, left_on="DIST_NUM", right_on="council_district")
    zoning_s = zoning[["ZONE_DISTRICT", "ZONE_DIST_TYPE", "medical_class", "restricted", "geometry"]].copy()
    zoning_s["pud"] = zoning["PUD_NUM"].where(zoning["ZONE_DISTRICT"] == "PUD").fillna("").astype(str)
    zoning_s["ZONE_DISTRICT"] = zoning_s["ZONE_DISTRICT"].fillna("—")

    # inverse mask: a big box minus Denver, to dim everything outside the county
    from shapely.geometry import box
    dg = denver.geometry.iloc[0]
    minx, miny, maxx, maxy = dg.bounds
    mask = gpd.GeoDataFrame(geometry=[box(minx - 200000, miny - 200000, maxx + 200000,
                                          maxy + 200000).difference(dg)], crs=denver.crs)

    sap_props = [c for c in ["name", "address", "note"] if c in saps]
    elig_props = ["acres", "zones", "council_district", "council_rep", "mi_to_nearest_existing_sap", "industrial", "restricted", "pud"]
    elig_props = [p for p in elig_props if p in elig]

    # Simplify the three result layers once, then make them mutually exclusive
    # (priority: off-limits > candidate > possible) so edges never overlap on the web map.
    def _simp(g, ft=1):  # fine enough that neighboring zone pieces still meet
        g = g.copy()
        g["geometry"] = g.geometry.simplify(ft, preserve_topology=True).make_valid().apply(_polygonal)
        return g
    excl_w = _simp(excl)
    ex_u = excl_w.union_all()
    elig_w = _simp(elig)
    elig_w["geometry"] = elig_w.geometry.difference(ex_u).apply(_polygonal)
    ind = elig_w["industrial"] == 1
    elig_w.loc[~ind, "geometry"] = elig_w[~ind].geometry.difference(elig_w[ind].union_all()).apply(_polygonal)
    rev_w = _simp(rev)
    rev_w["geometry"] = rev_w.geometry.difference(ex_u.union(elig_w.union_all())).apply(_polygonal)

    tot = dg.area / 43560
    stats = {
        "total_acres": round(tot),
        "excluded_acres": round(excl.acres.sum()),
        "eligible_acres": round(elig.acres.sum()),
        "industrial_acres": round(elig.loc[elig.industrial == 1, "acres"].sum()),
        "review_acres": round(rev.acres.sum()),
        "n_schools": int(sites_d["category"].str.contains("school").sum()),
        "n_elem": int((sites_d["level"] == "Elementary").sum()),
        "n_childcare": int((sites_d["category"] == "Childcare center").sum()),
        "n_campus": int(len(campus)),
        "n_homes": int(len(homes_d)),
        "zoned_acres": round(zoning.loc[zoning["medical_class"] == "Permitted", "geometry"].union_all().area / 43560),
        "buffer_ft": buffer_ft,
        "built": date.today().strftime("%b %d, %Y"),
        "mobile_note": mobile_note,
    }

    data = {
        "denver": to_geojson(denver.assign(n=1), ["n"], simplify_ft=15),
        "mask": to_geojson(mask.assign(n=1), ["n"], simplify_ft=15, nd=5),
        "council": to_geojson(council_j, ["DIST_NUM", "DIST_REP", "district_acres", "excluded_acres",
                                          "eligible_likely_medical_acres", "eligible_industrial_acres",
                                          "eligible_needs_review_acres",
                                          "pct_eligible_likely", "sensitive_sites", "existing_fixed_saps"],
                              simplify_ft=15),
        "exclusion": to_geojson(excl_w, ["acres"]),
        "eligible": to_geojson(elig_w, elig_props),
        "review": to_geojson(rev_w, [p for p in elig_props if p != "industrial"]),
        "zoning": to_geojson(zoning_s, ["ZONE_DISTRICT", "ZONE_DIST_TYPE", "medical_class", "restricted", "pud"],
                             simplify_ft=8, nd=6),
        "campus": to_geojson(camp, ["name"], simplify_ft=4),
        "sites": to_geojson(sites_d, ["name", "aka", "category", "address", "sources", "inside_denver",
                                      "grades", "level"]),
        "homes": to_geojson(homes_d, ["name", "address"]),
        "saps": to_geojson(saps, sap_props),
        "props": to_geojson(props, ["deal", "tier", "address", "unit", "zip", "price", "rate", "rate_unit", "nnn", "rent_month",
                                    "sqft", "sqft_max", "size_from_city", "fit", "about", "broker", "updated", "url",
                                    "page_checked", "checked_on", "zones", "pud", "restricted", "edge_ft", "borderline",
                                    "council_district", "mi_to_nearest_existing_sap", "rail_mi", "rail_name", "bus_ft"]),
        # background points as [lat, lon, name, address, extra]
        "ctx": {k: [[round(q.y, 5), round(q.x, 5), n, ad, ex] for q, n, ad, ex in
                    zip(g.to_crs(WGS84).geometry, g.name_, g.address, g.extra)]
                for k, g in ((k, (g[g.within(dg)] if k == "bus" else g)) for k, g in ctx.items() if k != "overdose")},
        "overdose": to_geojson(ctx["overdose"], ["tract", "rate", "lo", "hi", "state", "level"], simplify_ft=15),
        # per-district rule behind the zoning layer: [note, citation, plain name, plain description, type]
        "zrules": {r.zone_district: [r.note, r.citation, r.zone_name, r.zone_description, r.zone_type] for r in pd.read_csv(
            Path(__file__).resolve().parent / "zoning_medical_use.csv", keep_default_na=False).itertuples()},
        "stats": stats,
    }
    html = TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    html = html.replace("/*__DATA__*/null", payload)
    html = html.replace("__REPO_URL__", REPO_URL).replace("__SITE_URL__", SITE_URL)
    Path(out_path).write_text(html, encoding="utf-8")
    return out_path
