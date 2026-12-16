"""Background layers: transit, health services, food help and overdose deaths. None of them
affects which land counts as candidate or possible."""
import geopandas as gpd

DEN = "https://services1.arcgis.com/zdB7qR0BtYrg0Xpl/arcgis/rest/services"
# homeless shelters are left out on purpose: the city's file can include confidential locations
CONTEXT = {  # key: (url, name column, address column, extra column)
    "rail": (f"{DEN}/ODC_TRANS_RAILTRANSITSTATIONS_P/FeatureServer/212", "STATION_NAME", None, "LINE_NAME"),
    "bus": (f"{DEN}/ODC_TRANS_RTDBUSTOPS_P/FeatureServer/281", "STOP_NAME", None, "ROUTES"),
    "hospital": (f"{DEN}/ODC_SVCS_HOSPITAL_P/FeatureServer/495", "Facility_Name", "Address_Full", "Facility_Type_Detail"),
    "fqhc": (f"{DEN}/ODC_SVCS_FEDQUALHEALTHCENTERS_P/FeatureServer/493", "Facility_Name", "Address_Full", None),
    "treatment": (f"{DEN}/ODC_SVCS_TREATMENTFACILITIES_P/FeatureServer/342", "LOCATION_NAME", "ADDRESS_LINE_1", None),
    "hiv": (f"{DEN}/ODC_SVCS_HIVHEALTHPROVIDERS_P/FeatureServer/124", "PROVIDER_NAME", "ADDRESS_LINE1", None),
    "food": (f"{DEN}/ODC_HLTH_FOODASSIST_P/FeatureServer/473", "NAME", "ADDRESS", "TYPE"),
}
OVERDOSE = ("https://www.cohealthmaps.dphe.state.co.us/arcgis/rest/services/CHE_MAPS/"
            "cdphe_community_health_outcome_open_data/MapServer/7")


def load_context(fetch_layer, crs, denver_geom, nice, refresh=False):
    """{key: points with name_, address, extra}, clipped to Denver, plus 'overdose' tracts."""
    out = {}
    for k, (url, name, addr, extra) in CONTEXT.items():
        g = fetch_layer(f"ctx_{k}", url, refresh=refresh).to_crs(crs)
        g = g[g.geometry.notna() & ~g.geometry.is_empty]
        if k == "rail":
            g = g[g.STATUS == "Existing"]
        if "OPERATING_STATUS" in g:
            g = g[g.OPERATING_STATUS == "Active"]
        col = lambda c: g[c].fillna("").astype(str).str.strip() if c else ""
        d = gpd.GeoDataFrame({"name_": col(name).map(nice), "address": col(addr), "extra": col(extra)},
                             geometry=g.geometry, crs=crs)
        if k not in ("rail", "bus"):    # stations just over the line still serve Denver sites
            d = d[d.within(denver_geom)]
        if k == "hiv":                  # one dot per provider and address
            d = d.drop_duplicates(["name_", "address"])
        out[k] = d.reset_index(drop=True)
    t = fetch_layer("ctx_overdose", OVERDOSE, where="GEOID LIKE '08031%'", refresh=refresh).to_crs(crs)
    t["geometry"] = t.geometry.make_valid().intersection(denver_geom)
    out["overdose"] = gpd.GeoDataFrame({"tract": t.NAME.str.split(",").str[0], "rate": t.POD_DEATH_ADJRATE, "lo": t.POD_DEATH_L95CI,
                                        "hi": t.POD_DEATH_U95CI, "state": t.POD_DEATH_STATEADJRATE, "level": t.POD_DISPLAY},
                                       geometry=t.geometry, crs=crs)
    return out
