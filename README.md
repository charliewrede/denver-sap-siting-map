# Where can a syringe access program operate in Denver?

**Live map → https://charliewrede.github.io/denver-sap-siting-map/**

[![Interactive siting map](docs/preview.png)](https://charliewrede.github.io/denver-sap-siting-map/)

A geospatial siting screen built for a community partner who is looking for a location for a
syringe access program (SAP, also called a needle exchange) in Denver, Colorado. Denver's
municipal code bars these programs from operating within **1,000 feet** of any school or
childcare center. This project maps every piece of land in the city that clears that rule,
then filters it by zoning and breaks the results down by City Council district.

The pipeline is written in **Python (GeoPandas / Shapely)**. It pulls 12 live public datasets,
runs the buffer and overlay analysis in a projected coordinate system measured in feet, and
publishes an interactive **Leaflet + Turf.js** web map: hover to highlight a feature, click it for a pop-up
explaining it, or search an address for a full verdict.

> **Status:** preliminary screen, not a legal determination. Denver's Community Planning &
> Development (CPD) department makes the official distance measurement and zoning call.

---

## Key findings

| | Acres | Share of Denver |
|---|---:|---:|
| **Off-limits:** within 1,000 ft of a school or licensed childcare center | 29,740 | 30% |
| **Candidate areas:** clear of the 1,000 ft rule, zoning likely allows a clinic | 8,560 | 8.6% |
| **Possible:** clear of the 1,000 ft rule, zoning needs a CPD ruling | 9,141 | 9.2% |
| Clear of the 1,000 ft rule, but zoned residential, park or airport | 51,596 | 52% |

*Denver County: 99,037 acres. Buffered sites: 292 schools (124 public elementary) and 496 licensed childcare centers, including 62 just across the county line whose buffers reach into Denver.*

Candidate land by City Council district:

| District | Candidate acres | Possible acres | % of district that is a candidate area |
|---:|---:|---:|---:|
| 1 | 435 | 265 | 7.6% |
| 2 | 514 | 410 | 6.5% |
| 3 | 649 | 601 | 10.9% |
| 4 | 985 | 128 | 14.6% |
| 5 | 396 | 275 | 6.0% |
| 6 | 315 | 111 | 5.3% |
| 7 | 733 | 586 | 12.9% |
| 8 | 1,434 | 3,631 | 13.0% |
| 9 | 871 | 1,846 | 11.6% |
| 10 | 368 | 138 | 13.4% |
| 11 | 1,858 | 1,150 | 5.6% |

**Why the existing programs aren't in candidate areas:** the Harm Reduction Action Center
(112 E 8th Ave) is 554 ft from a school and operates under a 2025 Board of Public Health
variance, which the map correctly shows as off-limits. Access Point (936 E 18th Ave) clears the
1,000 ft rule but is zoned G-RO-5 (Residential Office), a district this screen marks as
"possible" pending CPD. That a program operates there suggests CPD may allow the use in
Residential Office zoning.

## What the map does

- **Click pop-ups on everything** (hover highlights): candidate and possible areas show their size, zone districts, council district and distance to the nearest existing program. Off-limits land names the school or childcare center that blocks it and the distance in feet. Unshaded land shows its zone district. Every school, childcare center and program dot shows its details.
- **Address check:** search an address (Esri geocoder) for a result card with the verdict, nearest school or center, distance, zone district and council district, plus a 1,000 ft circle and a measured line on the map.
- **Layer panel with built-in definitions:** every layer has an ⓘ explaining *what it is* and *why it matters*.
- **City Council district table:** sortable, with click-to-zoom.
- **Three basemaps** (light, streets, satellite). Everything outside Denver is dimmed.
- **Shareable links:** `#check=39.7214,-104.9876` opens a location check and `#district=9` opens a district.
- **Downloads:** all results as GeoJSON / CSV, plus a static PNG map.
- **Works on phones:** the sidebar becomes a slide-over panel.

## How it works (short version)

```
12 public ArcGIS REST layers ──► fetch_layer() (paginated, cached, error-checked)
        │
        ▼
Schools (NCES + Denver) ─┐
Childcare (Denver + CDEC)┼─► clean · filter · tag grade levels ──► 1,000 ft buffers (EPSG:2232, US ft)
School campus polygons ──┘                                              │
                                                                        ▼
Denver boundary ─────────────────────────────────────────► Off-limits zone = ∪ buffers ∩ Denver
Zoning (3,781 districts) ──► classify: likely / unconfirmed / unlikely ──┐
                                                                         ▼
                         Candidate = (Denver − off-limits) ∩ likely zoning
                         Possible  = (Denver − off-limits) ∩ unconfirmed zoning
                                                                         │
Council districts ──► acreage per district ◄─────────────────────────────┤
                                                                         ▼
            docs/index.html (Leaflet + Turf.js) · docs/data/*.geojson|csv · static PNG
```

Every step, decision and problem solved along the way is documented in
**[METHODOLOGY.md](METHODOLOGY.md)**.

## Run it yourself

```bash
git clone https://github.com/charliewrede/denver-sap-siting-map.git
cd denver-sap-siting-map

# either conda …
conda env create -f environment.yml && conda activate denver-sap-siting
# … or pip
python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt

python denver_sap_buffer.py            # downloads data on first run (~14 MB), builds docs/
python denver_sap_buffer.py --refresh  # force a fresh download of every source

python tests/verify_outputs.py         # data / geometry verification (32 checks)
python tests/browser_test.py           # headless-Chrome UI, hover/click and 400-point stress tests
node tests/real_mouse_test.mjs [url]   # moves a real Chrome mouse over the map (default: live site)
```

Open `docs/index.html` in a browser, or serve it with `python -m http.server -d docs` and
visit http://localhost:8000.

## Repository layout

```
denver_sap_buffer.py      analysis pipeline: download → clean → buffer → overlay → outputs
web_map.py                packages results as compact GeoJSON and renders the web map
templates/map_template.html   Leaflet/Turf front end (HTML/CSS/JS) the data is injected into
tests/verify_outputs.py   independent checks of the outputs against brute-force geometry
tests/browser_test.py     automated in-browser tests (headless Chrome)
tests/real_mouse_test.mjs real-cursor hover/click test via the Chrome DevTools Protocol
docs/                     the published GitHub Pages site (generated)
  index.html              interactive map
  data/                   GeoJSON + CSV downloads
  denver_sap_siting_map.png, preview.png
METHODOLOGY.md            full build documentation
```

## Data sources

| Data | Publisher | Used for |
|---|---|---|
| County boundary, council districts, zoning, public and non-public schools (points and campus polygons), child care licenses | [Denver Open Data Catalog](https://www.denvergov.org/opendata) (City and County of Denver) | Study area, district summaries, zoning screen, schools, childcare |
| Public school locations and school characteristics (grade span) | [NCES EDGE](https://nces.ed.gov/programs/edge/) (U.S. Dept. of Education) | Authoritative public/charter school list, elementary vs. secondary |
| Private school locations | NCES EDGE (Private School Survey) | Private schools |
| Licensed childcare providers | Colorado Dept. of Early Childhood (CDEC), via CDPHE open data | State-licensed centers, including across the county line |
| Existing program addresses | denvergov.org "Substance Use Support" page, geocoded with the U.S. Census Geocoder | Context layer |
| Basemaps and address search | Esri (World Light Gray, World Street Map, World Imagery, World Geocoder) | Web map |

Legal basis: Denver Revised Municipal Code, Chapter 24, Article V, § 24-157(c), as cited in the
[Board of Public Health minutes of May 22, 2025](https://www.denvergov.org/files/assets/public/v/1/public-health-and-environment/documents/bphe/bphe-special-meeting-minutes-may-22-2025.pdf).
A January 2025 Council bill to remove the distance requirement was vetoed, and the veto stood.

## Limitations

- **Zoning is a preliminary read.** Districts are grouped by whether they *likely* allow a clinic or medical office. CPD has not yet confirmed which use category a syringe program falls under.
- **Measurement method is unconfirmed.** Buffers are drawn from school campus outlines where mapped and from geocoded points otherwise. CPD may measure property line to property line.
- **Point accuracy:** childcare centers are geocoded addresses. A site within roughly 50–100 ft of a buffer edge should be treated as borderline (the map flags these).
- **Data currency:** each build pulls the latest data. The state childcare snapshot is dated December 2025, and the Denver layers were updated in 2026.

## License

Code: MIT (see [LICENSE](LICENSE)). Data belongs to its publishers and is used under their open-data terms.
