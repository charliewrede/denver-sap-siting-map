"""
Property listings (for sale and for lease), screened against the map's zones.

property_listings.csv is a hand-collected snapshot (see its checked_on column), not a live feed:
the big listing sites don't allow automated reading. On every build each property's whole parcel
is re-tested, so a listing moves or drops off if new school, childcare or zoning data changes it.
"""
from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests
from shapely import make_valid

LISTINGS = Path(__file__).resolve().parent / "property_listings.csv"
PARCELS = ("https://services1.arcgis.com/zdB7qR0BtYrg0Xpl/arcgis/rest/services/"
           "ODC_PROP_PARCELS_A/FeatureServer/245/query")
MIN_INSIDE = 0.90     # share of the parcel that must be candidate (or candidate + possible) land
BORDERLINE_FT = 50    # parcel closer than this to the off-limits zone is flagged


def load_listings(crs):
    d = pd.read_csv(LISTINGS, dtype={"zip": str}, keep_default_na=False)
    for c in ("price", "rate", "nnn", "sqft", "sqft_max"):
        d[c] = pd.to_numeric(d[c])
    return gpd.GeoDataFrame(d, geometry=gpd.points_from_xy(d.lon, d.lat), crs=4326).to_crs(crs)


def fetch_parcels(ls, raw, refresh=False):
    """City parcel(s) under each address. Owner names are deliberately not requested."""
    path = raw / "listing_parcels.geojson"
    if path.exists() and not refresh:
        p = gpd.read_file(path)
        if set(p.address) == set(ls.address):
            return p.to_crs(ls.crs)
    rows = []
    for r in ls.drop_duplicates("address").itertuples():
        q = {"f": "geojson", "geometry": f"{r.lon},{r.lat}", "geometryType": "esriGeometryPoint", "inSR": 4326,
             "outSR": 4326, "spatialRel": "esriSpatialRelIntersects",
             "outFields": "SITUS_ADDRESS_LINE1,D_CLASS_CN,COM_GROSS_AREA"}
        f = requests.get(PARCELS, params=q, timeout=60).json()["features"]
        if not f:   # the address point sits in the street: take the nearest parcel within 150 ft
            q.update(distance=150, units="esriSRUnit_Foot")
            f = requests.get(PARCELS, params=q, timeout=60).json()["features"]
        g = gpd.GeoDataFrame.from_features(f, crs=4326).to_crs(ls.crs)
        g["geometry"] = g.geometry.make_valid()
        d = g.distance(r.geometry)
        g = g[d <= d.min() + 0.1]
        rows.append({"address": r.address, "city_use": g.D_CLASS_CN.iloc[0],
                     "city_sqft": g.COM_GROSS_AREA.iloc[0] if len(g) == 1 else None,
                     "geometry": make_valid(g.union_all())})
    p = gpd.GeoDataFrame(rows, crs=ls.crs)
    p.to_crs(4326).to_file(path, driver="GeoJSON")
    return p


def screen_listings(raw, eligible, review, exclusion, elig_g, rev_g, council, saps, rail, bus, refresh=False):
    """Listings on candidate or case-by-case land, with the facts the map shows.

    tier = "candidate" (whole lot is candidate land) or "possible" (some or all is case by case)."""
    ls = load_listings(elig_g.crs)
    p = fetch_parcels(ls, raw, refresh).set_index("address").loc[ls.address]
    geo = list(p.geometry.values)
    cand = pd.Series([g.intersection(eligible).area / g.area for g in geo])
    poss = pd.Series([g.intersection(review).area / g.area for g in geo])
    ls["tier"] = ""
    ls.loc[cand + poss >= MIN_INSIDE, "tier"] = "possible"
    ls.loc[cand >= MIN_INSIDE, "tier"] = "candidate"
    ls["edge_ft"] = [round(g.distance(exclusion)) for g in geo]
    ls["borderline"] = (ls.edge_ft < BORDERLINE_FT).astype(int)
    # fill a missing building size from the assessor: whole single-parcel buildings for sale only
    city = pd.Series(pd.to_numeric(p.city_sqft).values)
    ls["size_from_city"] = (ls.sqft.isna() & (city > 0) & (ls.unit == "") & (ls.deal == "sale")).astype(int)
    ls["sqft"] = ls.sqft.where(ls.size_from_city == 0, city)
    # monthly rent for sorting and comparison: as listed, or estimated from the $/sq ft/year rate
    ls["rent_month"] = ls.rate.where(ls.rate_unit == "mo", (ls.rate * ls.sqft / 12).round(-1))
    for i in ls.index[ls.tier == ""]:
        print(f"  NOTE: listing dropped, only {cand[i] + poss[i]:.0%} of its parcel passes: {ls.address[i]} ({ls.deal[i]})")
    ls = ls[ls.tier != ""].copy()
    for i, r in ls.iterrows():
        src = elig_g if r.tier == "candidate" else rev_g
        z = src.loc[src.distance(r.geometry).idxmin()]
        ls.loc[i, ["zones", "pud"]] = [z.zones, z.pud]
        ls.loc[i, "restricted"] = int(z.restricted)
        ls.loc[i, "council_district"] = int(council.DIST_NUM[council.distance(r.geometry).idxmin()])
        ls.loc[i, "mi_to_nearest_existing_sap"] = round(saps.distance(r.geometry).min() / 5280, 2)
        d = rail.distance(r.geometry)
        ls.loc[i, ["rail_mi", "rail_name"]] = [round(d.min() / 5280, 2), rail.name_[d.idxmin()]]
        ls.loc[i, "bus_ft"] = int(round(bus.distance(r.geometry).min(), -1))
    return ls.reset_index(drop=True)
