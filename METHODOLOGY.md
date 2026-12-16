# Methodology & build log

This document records how the Denver syringe access program (SAP) siting screen was built,
step by step: the question, the legal research, every dataset and why it was chosen, each
processing step, the web map, the problems hit along the way, and how the results were
verified. File and function names refer to this repository.

**Contents**

1. [The question](#1-the-question)
2. [Legal research](#2-legal-research)
3. [Deciding what counts](#3-deciding-what-counts)
4. [Finding the data](#4-finding-the-data)
5. [Environment](#5-environment)
6. [The analysis pipeline, step by step](#6-the-analysis-pipeline-step-by-step)
7. [Building the web map](#7-building-the-web-map)
8. [Problems encountered and how they were solved](#8-problems-encountered-and-how-they-were-solved)
9. [Quality assurance](#9-quality-assurance)
10. [Publishing on GitHub Pages](#10-publishing-on-github-pages)
11. [Updating the analysis](#11-updating-the-analysis)

---

## 1. The question

A community partner wants to open a syringe access program (a needle exchange serving people
with opioid use disorder) in Denver. A city ordinance prohibits these programs within
1,000 feet of certain sites. The partner needed to know:

- **Where in Denver is a program allowed** under the distance rule?
- Of that land, **which areas are zoned** for a medical-type use?
- **Which City Council districts** have the most room? Council support matters.
- **Where are the existing programs**, so a new site extends coverage instead of duplicating it?

Constraints: Python with a GeoPandas-style stack, study area limited to the City and County
of Denver, and a result non-GIS staff can use.

## 2. Legal research

The first step was to pin down the actual rule rather than rely on a paraphrase.

| Finding | Source |
|---|---|
| **DRMC Chapter 24, Article V, § 24-157(c)** requires programs to operate at least 1,000 feet from "an elementary and/or secondary school meeting all the requirements of the compulsory education laws of the state or a licensed day care center, except for mobile outreach workers". | [Denver Revised Municipal Code](https://library.municode.com/co/denver/codes/code_of_ordinances?nodeId=TITIIREMUCO_CH24HESA_ARTVDI_DIV4QUNEEXTRREPR_S24-157REQUNEEXTRREPR) |
| Variances are granted by the **Board of Public Health**. In May 2025 the Harm Reduction Action Center (HRAC) received one for 112 E 8th Ave, which is within 1,000 ft of a childcare center. | Same minutes |
| In January 2025 City Council voted 8–5 to remove the distance requirement and the cap on the number of sites. **The Mayor vetoed the bill and Council did not override**, so the 1,000 ft rule still stands. | Colorado Politics / Denver Gazette / Axios coverage, Jan 2025 |
| The ordinance does not say how the 1,000 ft is measured. Community Planning & Development (CPD) performs the measurement. | Partner meeting notes |
| The facility must also sit in a zone district that allows a medical-type use (a CPD determination). | Partner meeting notes |

The ordinance text was the single most important finding. The initial brief said "elementary
schools," but the code says **elementary *and/or secondary*** schools, so middle and high schools
are buffered too.

The full Municipal Code site (Municode) blocks automated access, so the operative sentence was
taken from the BPHE minutes, which quote it while applying it.

## 3. Deciding what counts

Open questions went back to the partner. Answers received:

| Question | Decision | Rationale |
|---|---|---|
| Which childcare facilities? | **Licensed childcare centers only.** Family/home daycares are shown on the map but not buffered. | The ordinance says "childcare *center*"; the partner confirmed licensed centers only. |
| Which schools? | **All elementary schools** (partner), plus middle and high schools. | The ordinance says "elementary and/or secondary." |
| Public only? | **Public, charter and private.** | The ordinance does not restrict by school type. |
| Lapsed childcare licenses? | **Excluded.** Kept: active Denver licenses plus every state-licensed (CDEC) center. | "Licensed only." 22 lapsed or pending city records were dropped. |
| Measurement method | **Still open.** Interim approach: measure from school campus outlines where mapped, otherwise from points. | Waiting on CPD. |
| Zoning | Use the code's rule for "Dental / Medical Office or Clinic" in every district (§6.8). **Still open:** whether a syringe program counts as that use. | Denver Zoning Code use tables; waiting on CPD for the use category. |

### School-by-school review (December 2026)

The first version used the Board minutes' paraphrase ("primary or secondary school or childcare
center"). The ordinance itself is narrower: a school must meet the state **compulsory education
laws**, and a day care center must be **licensed**. Under C.R.S. § 22-33-104 that means a school
serving children aged 6 to 17, or a private school teaching a basic academic education. Every
record in the four school lists was screened against that text.

| Decision | Records | Effect |
|---|---:|---|
| **Keep** | 498 | Elementary, middle or high school. Includes facility schools and private schools with no evidence of closure. |
| **Reclassify as childcare** | 58 | Preschool, kindergarten or daycare, not a compulsory-age school, but a licensed day care center. **Still buffered**, including any mapped campus. |
| **Remove** | 12 | Neither. Eight sites came off the map; the other four records are closed schools whose building still houses another school. |

Sites removed: Columbian and Schmitt elementaries (closed 2025), the former locations of Summit
Academy (5590 W Evans) and the French American School (2350 N Gaylord), St Francis de Sales
(closed 2021), Evoke Behavioral Health (therapy clinic), and Dalton Gang Preschool and Family Flex
(no current license). Together they returned 270 acres from the off-limits zone, 42 of them
candidate acres.

Licenses were checked by address against the state's live licensing report (updated December 10,
2026). Decisions and evidence are in `school_review.csv`; the pipeline applies that file on every
run and reports any row that no longer matches the source data. The full list is published as
`docs/data/school_review.csv`.

## 4. Finding the data

All data comes from public ArcGIS REST services, so the pipeline can re-download fresh data on
every run instead of depending on files someone emailed. Discovery involved listing the City of
Denver's ArcGIS Online organization (`services1.arcgis.com/zdB7qR0BtYrg0Xpl`, 1,200+ services)
and filtering for relevant names, then inspecting each candidate's fields, record count and
last-edit date.

| Key | Layer | Records | Notes |
|---|---|---:|---|
| `county` | Denver `County_Boundary__Area_` (layer 28) | 12 | Filter `COUNTY = 'Denver'`. |
| `council` | `ODC_ADMN_COUNCILDIST_A` (3) | 13 | 11 districts plus 2 at-large seats (whole city), which are dropped. |
| `zoning` | `ODC_ZONE_ZONING_A` (209) | 3,783 | Edited Dec 9, 2026. More than the 2,000-record page size, so pagination is required. |
| `den_pub_schools` | `ODC_EDU_PUBLICSCHOOLS_P` (258) | 220 | Messy: admin buildings, blank names, out-of-county sites, no grade levels. Used only as a supplement. |
| `den_priv_schools` | `ODC_EDU_NONPUBLICSCHOOLS_P` (256) | 88 | |
| `den_pub_campus` / `den_priv_campus` | `…SCHOOLSAREA_A` (259 / 257) | 175 / 88 | School grounds polygons, so distance can be measured from the property edge. |
| `den_childcare` | `ODC_BUSN_CHILDCAREFACILITY_P` (24) | 466 | Denver child care licenses, with status and type. |
| `nces_public` | NCES EDGE `Public_School_Locations_Current` | 498 in bounding box | The authoritative public and charter list. |
| `nces_chars` | NCES `School_Characteristics_Current` (1) | 684 | Grade span (`GSLO`/`GSHI`) for Denver and the three neighboring counties. |
| `nces_private` | NCES `Private_School_Locations_Current` | 85 in bounding box | |
| `cdec_childcare` | CDPHE/CDEC `cdphe_cdec_licensed_childcare_providers` MapServer | 1,254 in bounding box | State-licensed providers, data date December 1, 2025. |

Why use **two sources each** for schools and childcare? No single list was complete or clean.
NCES is authoritative for public schools but does not cover Denver's private-school list
fully. Denver's child care licenses cover only Denver, while CDEC covers neighboring cities.
Overlapping buffers simply merge, so duplicates between sources cannot distort the
exclusion zone. They are merged only for display (§7.2).

## 5. Environment

- Python 3.11 with geopandas 1.1.1, shapely 2.1.2, pandas 2.3.3, pyproj 3.7.2, matplotlib 3.10.6 and requests 2.32.5 (`requirements.txt` / `environment.yml`).
- Front end: Leaflet 1.9.4 and Turf.js 7.1.0 from unpkg. No build step.
- Testing: headless Google Chrome.

## 6. The analysis pipeline, step by step

Everything below lives in `denver_sap_buffer.py` and runs with one command:
`python denver_sap_buffer.py`.

### 6.1 Download (`fetch_layer`)

- Reads the layer's `maxRecordCount`, then pages through `query` with `resultOffset` / `resultRecordCount` until a short page arrives and no `exceededTransferLimit` flag is set.
- Requests GeoJSON in WGS 84 (`outSR=4326`).
- Optional bounding-box filter for statewide or national layers (NCES, CDEC).
- **Caches** each layer as `data/raw/<key>.geojson`. `--refresh` forces a fresh download.
- **Fails loudly:** ArcGIS returns errors with HTTP 200 and an `{"error": …}` body, so the code checks for that key and raises. It also raises when a query returns zero features. Three retries with back-off handle transient network errors.

### 6.2 Study area

The Denver polygon is selected, unioned and repaired (`make_valid().buffer(0)`), then
projected to **EPSG:2232, NAD83 / Colorado Central (US survey feet)**. All distance and area
work happens in this CRS, so "1,000" means 1,000 ft and areas convert directly to acres
(÷ 43,560). Measuring in degrees (WGS 84) or Web Mercator would distort distances by roughly
30% at Denver's latitude.

### 6.3 Cross-border reach

A school in Glendale (an enclave surrounded by Denver), Aurora or Englewood constrains Denver
land within 1,000 ft of it. The Denver polygon is buffered by 1,000 ft, its bounding box is
used to query NCES and CDEC, and every site within 1,000 ft of the county line is kept. That
adds 60 out-of-county sites.

### 6.4 Assembling the sensitive sites

All sources are normalized to one schema (`name, address, category, source, grades, level`)
by the `pts()` helper.

- **Public schools:** NCES (primary), plus Denver's layer after removing blank names and administrative facilities. A regular expression filters names such as `PURCHASING`, `ADMIN`, `WAREHOUSE`, `SERVICES CENTER`, `AUXILIARY`, `EDUCATIONAL SERVICES`.
- **Private schools:** NCES private plus Denver non-public.
- **Childcare centers:** Denver licenses with `LIC_TYPE = 'CHILD CARE'` and `LIC_STATUS = 'LICENSE ISSUED - ACTIVE'`, plus CDEC providers of type *Child Care Center*, *School-Age Child Care Center* or *Preschool Program*. Homes, camps and youth organizations are excluded.
- **Family child care homes** go into a separate, unbuffered reference layer.

Result: 1,383 raw site records (815 childcare, 434 public school, 134 private school). After the
school review (§3), 1,371 remain (873 childcare, 411 public school, 87 private school).

### 6.5 Grade levels (elementary vs. secondary)

NCES characteristics are joined to NCES locations on `NCESSCH`. A school is **Elementary** if
its grade span overlaps K–5 (so ECE–8 and K–8 schools count), otherwise **Secondary**. Denver-
layer schools get grades by matching a normalized name (`norm_name()`: lower-case, strip
punctuation and words such as "school", "the", "denver") to NCES, falling back to keywords in
the name ("Elementary", "ECE-8", "K-8", "High", "Middle"). Coverage check: all 200 Denver
public schools listed by NCES are present, and 112 are NCES-classified elementary schools.
Grade level affects only display. **Every school is buffered.**

### 6.6 School campus polygons

Denver's campus polygons are used **only if a school point lies within 100 ft of them**, which
filters out administrative parcels. Of 263 polygons, 257 qualify. Buffering the polygon
measures 1,000 ft from the property edge, the conservative reading in case CPD measures
property line to property line.

### 6.7 The 1,000 ft exclusion zone

```python
sources   = sites.geometry  ∪  campus.geometry
exclusion = union(sources.buffer(1000)) ∩ Denver
outside   = Denver − exclusion
```

### 6.8 Zoning classification (`classify_zoning`)

The first version estimated which districts allow a clinic from their names. It now uses the code.
For all 184 zone districts in the city, `zoning_medical_use.csv` records the use-table entry for
"Dental / Medical Office or Clinic" (§ 11.12.4.6.B.1) and its citation. Sources are the Denver
Zoning Code (Articles 3-9) and, for land never rezoned in 2010, Former Chapter 59.

The `zone_type` column sorts the districts into 12 plain-language types (such as Main street or
Industrial mixed use) for the map's zoning filter. These are this project's own groupings, not
official categories, and they do not affect which land counts as candidate or possible.

| Tier | Rule | Acres in Denver |
|---|---|---:|
| **Permitted** | Allowed with a standard zoning permit (or by right in Former Chapter 59), and no waiver or condition on record | 17,495 |
| **Case by case** (shown as "Possible") | PUDs; properties with a recorded waiver or condition; districts with public notice (G-RO, CMP-EI), size or setback limits (R-MU-20), or rules that vary by sub-area (Gateway) | 9,003 |
| **Not permitted** | Listed as not permitted, or not listed | 72,336 |

What changed from the estimate:

- **Added:** industrial I-A / I-B and residential mixed use (*-RX), which the tables allow.
- **Removed:** D-CV, CMP-NWC-R, B-A-4, R-3-X and R-X (not permitted) and R-5 (city-run health centers only).
- **Moved to case by case:** 6,119 acres of otherwise permitted land with a waiver or condition. The zoning layer records that one exists, not what it says.

**Plain-language descriptions.** The same file gives every district a name and a one- or two-sentence
description, paraphrased from the code's intent statements or, for most Former Chapter 59 districts,
from the city's Zone District Descriptions page. `description_source` records which. They are
summaries: the code itself governs.

This shows where a medical office is allowed. Whether a syringe program *is* that use is CPD's call.

### 6.9 Overlay

```python
candidate = outside ∩ union(permitted zoning)
possible  = (outside ∩ union(case-by-case zoning)) − candidate
industrial = candidate ∩ union(permitted I-A / I-B zoning)   # subset, shaded separately
```

Industrial candidate land (5,835 of 12,088 acres) meets the same rules but gets its own color and
switch, since much of it is warehouses and rail yards. Industrial mixed use (I-MX) stays in the main
group. The `industrial` field in `eligible_areas.geojson` carries the flag.

Areas are then cut along zone district lines (`split_by_zone`), so each polygon has exactly one kind
of zoning to describe: 815 candidate and 402 possible polygons. Each PUD is kept separate. The cut
does not change the total acreage.

Each result is exploded to single polygons. Slivers under 2,500 sq ft (about 50 × 50 ft, too
small to hold a building) are dropped, and acreage is computed.

### 6.10 Council district attribution

Each candidate/possible polygon is tagged with the council district holding its
representative point. Per-district totals (district acres, excluded, candidate, possible, %
candidate, site counts, existing programs) are computed by exact intersection and written to
`eligible_area_by_council_district.csv`.

### 6.11 Existing programs

The two fixed sites listed on denvergov.org (HRAC, 112 E 8th Ave; Access Point, 936 E 18th Ave)
are geocoded with the U.S. Census one-line geocoder. Each candidate polygon records its distance
in miles to the nearest program. Vivent Health's Lifepoint is mobile and is noted on the map.

### 6.12 Outputs

- **Geometry repair on export:** converting to WGS 84 can introduce microscopic self-intersections, which caused 2 invalid polygons in the first export. Each layer is passed through `make_valid()`, polygon parts are kept, and an `assert` guarantees validity before writing.
- `docs/data/`: three GeoJSON layers, site lists (raw and de-duplicated), and the district CSV.
- `docs/denver_sap_siting_map.png`: a static matplotlib map (DIA panhandle cropped for legibility).
- `docs/index.html`: the web map (§7).

## 7. Building the web map

### 7.1 Why a custom Leaflet page instead of folium

The first version used folium. Feedback was blunt ("looks bad"), and two concrete problems
surfaced:

1. **"Access blocked" tiles.** folium's OpenStreetMap layer loads `tile.openstreetmap.org`. OSM's tile policy rejects requests without a `Referer`, and a page opened from disk (`file://`) sends none, so the tiles show "418 Access blocked."
2. **Limited control** over the legend, layer panel, interactions and mobile layout.

The map was rebuilt as a hand-written Leaflet template (`templates/map_template.html`). Python
(`web_map.py`) still generates it: it packages the analysis results as compact GeoJSON and
injects them into the template, producing a single self-contained HTML file that works from
disk or from any static host.

### 7.2 Packaging the data (`web_map.py`)

- **Simplification** (in feet, before reprojection): 1 ft for the buffer and result polygons (so neighboring zone pieces still meet), 8 ft for zoning, 15 ft for boundaries. Coordinates are snapped to a 6-decimal grid (about 10 cm) with `shapely.set_precision`, which keeps polygons valid, unlike plain rounding (see problem #18). After simplifying, each result layer has the layers above it subtracted (candidate minus off-limits, possible minus both), so a point on screen belongs to exactly one category. The file went from 9 MB (folium) to 3 MB.
- **De-duplication for display** (`dedupe_sites`): points of the same type within 150 ft are merged, and same-named schools from different sources are merged up to 2,000 ft apart (a union-find over spatial clusters). NCES records take precedence for name and location. 1,371 records become 741 unique sites. The buffer itself always uses every record.
- **Campus labels:** each campus polygon takes the name of its nearest school, so the location check can say "Contemporary Learning Academy (campus edge)."
- An **inverse mask** (a large box minus Denver) dims everything outside the county.

### 7.3 Front-end features

- **Panes and z-order:** basemap → mask → result polygons → boundary lines → basemap labels → site dots → district numbers → program markers → location check → tooltips. Basemap street labels sit *above* the colored polygons so they stay readable.
- **Canvas rendering** keeps several thousand vector features responsive.
- **Hover highlights, click opens a popup** (`hoverable()`, `growOnHover()`): the same interaction pattern as my earlier Leaflet maps (DPS school-risk map, Gateway2Work resource map). Hovering a polygon thickens its outline and brings it forward; hovering a dot enlarges it; nothing opens. Clicking opens one shared Leaflet popup with that feature's card. Cards are computed at the click point: on off-limits land, the nearest school or center (and its distance) is found; on unshaded land, the zone district is looked up. An invisible Denver-wide fill at the bottom of the polygon canvas makes unshaded land clickable. Clicks work the same on touch screens.
- **Pointer routing:** a Leaflet canvas captures all mouse events over its full extent, so only one canvas (the polygon pane) is interactive. Line, mask, label and check panes are `pointer-events:none`, and the site dots use an SVG renderer whose container passes events through to the polygons beneath.
- **Address check** (`check()`, used by the search box and `#check=` links):
  1. Point-in-polygon tests (Turf `booleanPointInPolygon` with bounding-box pre-filtering) against Denver, the exclusion zone, candidate and possible areas, zoning and council districts.
  2. Nearest sensitive feature: distance to every site point plus distance to every campus outline (`pointToLineDistance`, flattened to simple LineStrings).
  3. A verdict: Off-limits / Candidate area / Possible / Clear of 1,000 ft, wrong zoning / Outside Denver.
  4. A **borderline warning** when the nearest site is 900–1,100 ft away.
- **Address search:** Esri World Geocoder `suggest` (autocomplete, biased to Denver) then `findAddressCandidates`. It sends CORS headers and needs no API key.
- **Basemaps:** Esri World Light Gray (+ reference labels), Esri World Street Map, Esri World Imagery (+ boundaries/places and transportation labels).
- **Plain-language layer names** with ⓘ definitions ("What it is" / "Why it matters") after user feedback that the original names were confusing. One vocabulary is used everywhere: *Candidate*, *Possible*, *Off-limits*, *Wrong zoning*.
- **Deep links:** `#check=lat,lng` and `#district=N`.
- **Mobile:** under 820 px the sidebar becomes a full-width slide-over with a ☰/✕ toggle.
- **Security hygiene:** every data-derived string passes through an `esc()` HTML-escaping helper before insertion.

## 8. Problems encountered and how they were solved

| # | Problem | Cause | Fix |
|---|---|---|---|
| 1 | First run: script crashed reading the Denver boundary | The layer named `County_Boundary` holds the 7 *surrounding* metro counties, not Denver | Switched to `County_Boundary__Area_` (layer 28), filtered `COUNTY='Denver'` |
| 2 | NCES/CDEC bounding-box queries returned 0 rows | Consequence of #1: an empty Denver polygon produced a NaN bounding box | Fixed by #1. Zero-row queries now raise an error instead of passing silently |
| 3 | `ODC_*` services returned "Invalid URL" | Layer IDs aren't 0 (e.g., zoning is layer 209) | Read each service's layer list to get the IDs |
| 4 | Zoning stopped at 2,000 features | Server page size | Pagination with `resultOffset` |
| 5 | `TopologyException` during overlay | Invalid source polygons (zoning, council, county) | `make_valid().buffer(0)` on inputs and intermediate results |
| 6 | Council table crashed with a NaN district number | Two at-large seats are stored as citywide polygons with no district number | Filter `DIST_NUM.notna()` |
| 7 | District 11 showed 84% eligible | DIA typed as "Commercial Mixed Use" | DIA set to "not permitted" |
| 8 | Map tiles said "Access blocked" | OSM tile policy rejects referrer-less `file://` requests | Esri tiles |
| 9 | "Streets" basemap showed "API KEY REQUIRED" | CARTO's raster basemaps now require a key | Esri World Street Map |
| 10 | 60 public schools had no grade level | City-layer duplicates more than 150 ft from the NCES point weren't merged | Name-based matching and keyword fallback; 9 unknown remain, mostly private or preschool records mislabeled as public |
| 11 | 2 exported polygons invalid | Reprojection to WGS 84 created self-intersections | Repair, then assert validity on export |
| 12 | Location check crashed near some campuses | Campuses with holes produce MultiLineStrings; Turf's `pointToLineDistance` accepts only LineStrings | `turf.flatten` to simple LineStrings (found by the automated browser test) |
| 13 | Shared `#check=` link would error on phones | Panel function referenced a variable declared later in the script | Self-contained, hoisted `setPanel()` |
| 14 | Distance label hidden under the 1,000 ft circle | Same z-index as the drawing pane | Tooltip pane raised above |
| 15 | Private individuals' names in UI text | Copied from partner correspondence | Replaced with "the project partner" before publishing |
| 16 | Click-to-check felt clunky | A click drew a full verdict panel and rings for every spot | Replaced with per-feature cards; final design (§7.3): hover highlights, click opens a popup, matching the author's other maps. The full check stays on the address search |
| 17 | Hover cards never appeared in the automated test | The hover throttle used `requestAnimationFrame`, which does not run in headless Chrome (and stalls in background tabs) | Timer-based throttle (`setTimeout`, 16 ms) |
| 18 | Pop-up occasionally named the wrong category, or none, near small features | Rounding coordinates to 6 decimals collapsed some tiny rings into self-touching, invalid polygons. The canvas renderer and Turf's point-in-polygon then disagreed about what was under the mouse. Separately simplifying each layer left sub-acre overlaps between categories. | Validity-preserving snapping (`set_precision` after `make_valid`, with a fallback), each layer differenced against the ones above it, and new tests: every web polygon valid, web layers overlap < 0.05 ac |

## 9. Quality assurance

Three test scripts ship with the repo and all pass on the published build.

**`tests/verify_outputs.py`** (35 checks, run against independent computations):

1. Every cached layer's record count equals the live server's count (12 layers).
2. All exported polygons are valid (3 layers).
3. Candidate, possible and off-limits areas never overlap, and all lie within Denver (4 checks).
4. **3,000 random points in Denver:** for each, the true distance to the nearest of all 1,628 buffer sources (site points and campus polygons) is computed by brute force (STRtree nearest). "Within 1,000 ft" must match membership in the exported exclusion zone. **0 mismatches** (4 points within 3 ft of the line skipped).
5. The same points: candidate/possible membership must match re-applying `classify_zoning` to the raw zoning layer. **0 mismatches.**
6. The polygons embedded in `index.html` itself: every feature of all 7 web layers is valid, and candidate, possible and off-limits overlap by less than 0.05 ac.

**`tests/browser_test.py`** (headless Chrome, injected into a throwaway copy of the page):

- Verdicts at known points (one per category, plus HRAC, which must be off-limits).
- All 14 layer switches toggle cleanly, all 15 ⓘ panels open with content, all 3 basemaps load, all 11 districts select and zoom, and the table sorts.
- The live geocoder resolves "1437 Bannock St" (City and County Building).
- **Stress test:** 400 random points; the in-browser verdict must equal the Python verdict computed from full-precision polygons (points within 25 ft of a category edge are skipped, since the web layers are simplified by 4 ft). **400/400 match, 0 exceptions.**
- **Mouse tests:** mouse events are dispatched at the exact screen pixel of an off-limits, candidate, possible and unshaded point and of a site dot. Hovering must open no popup; clicking must open the right one, which also proves no pane is blocking the polygon layer. Another check confirms a bare map click no longer runs a location check.
- Fails on any uncaught JavaScript error.

**`tests/real_mouse_test.mjs`** (Node 18+, drives real Chrome via the DevTools Protocol): synthetic
DOM events can pass while a real cursor fails, so this test moves the actual browser mouse
(`Input.dispatchMouseEvent`) across a candidate area, a possible area, an off-limits area and a
childcare dot. Each time, hovering must highlight the feature without opening anything, and a
real click must open the matching popup. It runs against the live site by
default (`node tests/real_mouse_test.mjs`) or any URL (`node tests/real_mouse_test.mjs http://localhost:8000/`).

Visual QA was done with headless-Chrome screenshots at desktop size (1600 × 1000) and inside
true 390 px phone frames.

## 10. Publishing on GitHub Pages

- The pipeline writes the site straight into `docs/`. GitHub Pages serves the `main` branch's `/docs` folder.
- `docs/.nojekyll` stops Jekyll processing, so files are served as-is.
- `data/raw/` (14 MB of cached source data) is git-ignored and re-created on demand.
- The page carries Open Graph / Twitter meta tags and a 1,200 × 630 `docs/preview.png`, so links unfurl with an image on LinkedIn, Slack and similar sites. The preview was captured with headless Chrome:

```bash
python -m http.server 8765 -d docs &
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --hide-scrollbars \
  --window-size=1200,630 --virtual-time-budget=15000 \
  --screenshot=docs/preview.png "http://localhost:8765/#check=39.721381,-104.987603"
```

## 11. Updating the analysis

| When this happens | Change this |
|---|---|
| CPD names a different use category, or changes a district's rule | Edit `zoning_medical_use.csv` and rerun |
| CPD says distance is measured property line to property line | Join childcare points to Denver parcels (`ODC_PROP_PARCELS_A`) and buffer the parcel polygons, the same way school campuses are handled |
| The city decides only elementary schools count | Filter `sites` to `level == "Elementary"` before buffering |
| The partner shortlists addresses | Use the map's search, or add a CSV of addresses to geocode and test in the pipeline |
| A new program opens / an address changes | Edit `EXISTING_SAPS` |
| Refresh the data | `python denver_sap_buffer.py --refresh`, then run both test scripts, then commit `docs/` |

## Buildings for sale and lease

`property_listings.csv` is a hand-collected snapshot (December 16, 2026) from broker sites, the MLS
feed, Realmo, PropertyShark and web search results. Crexi, LoopNet, CityFeet and Showcase refuse
automated reading, and only the first pages of the larger lease lists were read, so it is incomplete.

- **Screen:** `listings.py` looks up each property's city parcel. At least 90% of the lot must be
  candidate land ("candidate"), or candidate plus case-by-case land ("possible"). Lots within 50 ft
  of the off-limits zone are marked borderline.
- **Left out:** warehouses, restaurants and bars, lodging, apartments, coworking, bare land,
  business-only sales, large downtown towers, and buildings in long single-tenant leases.
- **Fit groups** are this project's own judgment from the listing text, not a building inspection.
- **Unconfirmed** listings (`page_checked` = 0) were seen only in search results, a page summary or an
  out-of-date page.
- **Monthly rent** (`rent_month`) is as listed, or the yearly rate x smallest size / 12. Triple-net (NNN)
  rents exclude taxes, insurance and upkeep.
- **Sizes** missing from a sale listing come from city assessor records where one parcel holds the building.
- **To refresh:** edit the CSV, update `checked_on`, and rebuild.

## Background layers

`context.py` loads transit stops, hospitals, community health centers, treatment, HIV care and food
pantries from Denver Open Data, and overdose death rates by census tract from the state health
department. None of them affects the screen.

- The overdose rate is age-adjusted, covers 2019-2023, and counts deaths involving a prescription
  opioid or heroin by where people lived. Tracts with no deaths or too few to publish are gray.
- Homeless shelters are left out because the city's file can include confidential locations.
