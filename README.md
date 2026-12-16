# Denver Harm Reduction Map

**Live map → https://charliewrede.github.io/denver-sap-siting-map/**

[![Interactive siting map](docs/preview.png)](https://charliewrede.github.io/denver-sap-siting-map/)

## What are the primary goals of this map?

The interactive map helps harm reduction agencies in the City and County of Denver identify areas where they could consider opening a fixed-site syringe access program (SAP). It applies Denver’s siting criteria in a consistent, transparent way. These criteria include a limit of three programs, a minimum distance of 1,000 feet from schools and childcare centers, and zoning that permits health care uses.

The map provides a shared starting point for evaluating potential locations. Agencies can use it to narrow their property search and weigh the results alongside community preferences, partner expertise, and other information about individual sites before making a real estate decision.

## Overview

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
| **Off-limits:** within 1,000 ft of a school or licensed childcare center | 29,470 | 30% |
| **Candidate areas:** clear of the 1,000 ft rule, zoning code allows a medical office or clinic | 12,088 | 12% |
| &nbsp;&nbsp;&nbsp;of which on industrial land (I-A, I-B), shaded blue on the map | 5,835 | 5.9% |
| **Possible:** clear of the 1,000 ft rule, zoning is case by case (custom zoning, waivers, extra review) | 5,500 | 5.6% |
| Clear of the 1,000 ft rule, but the zoning code does not allow a medical office or clinic | 51,979 | 52% |

*Denver County: 99,037 acres. Buffered sites: 237 schools (117 elementary) and 504 licensed childcare centers, including 60 just across the county line whose buffers reach into Denver.*

Candidate land by City Council district:

| District | Candidate acres | Of which industrial | Possible acres | % of district that is a candidate area |
|---:|---:|---:|---:|---:|
| 1 | 508 | 143 | 196 | 8.8% |
| 2 | 808 | 305 | 117 | 10.2% |
| 3 | 1,113 | 573 | 137 | 18.8% |
| 4 | 533 | 0 | 535 | 7.9% |
| 5 | 268 | 0 | 404 | 4.1% |
| 6 | 275 | 23 | 97 | 4.6% |
| 7 | 1,247 | 512 | 81 | 21.9% |
| 8 | 3,868 | 2,561 | 1,197 | 35.2% |
| 9 | 2,600 | 1,718 | 111 | 34.5% |
| 10 | 311 | 0 | 172 | 11.4% |
| 11 | 555 | 0 | 2,453 | 1.7% |

**Why the existing programs aren't in candidate areas:** the Harm Reduction Action Center
(112 E 8th Ave) is about 438 ft from a school's property line and operates under a 2025 Board of Public Health
variance, which the map correctly shows as off-limits. Access Point (936 E 18th Ave) clears the
1,000 ft rule but is zoned G-RO-5 (Residential Office), where the
zoning code allows a medical office but calls for permit review with public notice, so the map
marks it "possible."

## What the map does

- **Click pop-ups on everything** (hover highlights): candidate and possible areas are split by zone district, and each piece opens with a plain-language description of its zoning, then its size, the rule for a medical office, council district and distance to the nearest existing program. Off-limits land names the school or childcare center that blocks it and the distance in feet. Unshaded land describes its zoning too. Every school, childcare center and program dot shows its details.
- **Address check:** search an address (Esri geocoder) for a result card with the verdict, nearest school or center, distance, zone district and council district, plus a 1,000 ft circle and a measured line on the map.
- **Find land by zoning:** search a zone code or name (`C-MX`, `main street`, `PUD 168`) or pick one of 12 zoning types. The candidate, possible and medical office zoning layers show only the matches, with acres per zone and a sortable table of the individual areas (click a row to zoom to it). `#zoning=C-MX` in the link opens the map already filtered.
- **Buildings for sale and lease:** 132 advertised properties (70 for sale, 62 for lease) on candidate or case-by-case land, grouped by how ready they are for a clinic, with price or rent, size, nearest transit and a link to the listing. A snapshot from December 16, 2026, not a live feed or a complete list.
- **Need and services nearby:** overdose death rates by census tract, rail stations, bus stops, hospitals, community health centers, treatment, HIV care and food pantries. Off until you switch them on. For context only; none of them changes the candidate areas.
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
Zoning (3,783 districts) ──► use tables: permitted / case by case / no ─┐
                                                                         ▼
                         Candidate = (Denver − off-limits) ∩ permitted zoning
                         Possible  = (Denver − off-limits) ∩ case-by-case zoning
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

python tests/verify_outputs.py         # data / geometry verification (35 checks)
python tests/browser_test.py           # headless-Chrome UI, hover/click and 400-point stress tests
node tests/real_mouse_test.mjs [url]   # moves a real Chrome mouse over the map (default: live site)
```

Open `docs/index.html` in a browser, or serve it with `python -m http.server -d docs` and
visit http://localhost:8000.

## Repository layout

```
denver_sap_buffer.py      analysis pipeline: download → clean → buffer → overlay → outputs
web_map.py                packages results as compact GeoJSON and renders the web map
property_listings.csv     hand-collected listings, re-screened on every build by listings.py
context.py                transit, health service, food and overdose layers
zoning_medical_use.csv    medical-office rule and code citation for all 184 zone districts
school_review.csv         site-by-site decisions on records in the school lists, with evidence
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

## Sources

- *Denver Revised Municipal Code*, ch. 24, art. V, §§ 24-157–24-158. [Municode](https://library.municode.com/co/denver/codes/code_of_ordinances?nodeId=TITIIREMUCO_CH24HESA_ARTVDI_DIV4QUNEEXTRREPR_S24-157REQUNEEXTRREPR)
- Denver Board of Public Health & Environment. (2019, February 7). *Rules and regulations governing syringe access and treatment referral programs (SAPs)*. City and County of Denver. [Program rules](https://denvergov.org/files/assets/public/v/1/public-health-and-environment/documents/bphe/2-7-19_rulesregs_governingsyringe-accessprograms.pdf)
- Colorado Department of Public Health and Environment. (2026, February 6). *CDEC Colorado licensed childcare providers* [Data set]. Colorado Geospatial Portal. [Licensed provider locations](https://geodata.colorado.gov/datasets/ba8161673d734074a081006adc7ea496_0)
- *Denver Zoning Code*, art. 11, § 11.12.4.6(B)(1) (as amended through May 7, 2026). [Denver Zoning Code](https://denvergov.org/files/assets/public/community-planning-and-development/documents/zoning/denver-zoning-code/denver_zoning_code_article11_use_limitations.pdf)
- Denver Community Planning and Development. (n.d.). *E-permits application guide*. City and County of Denver. [Zoning letters and permits](https://denvergov.org/Government/Agencies-Departments-Offices/Agencies-Departments-Offices-Directory/Community-Planning-and-Development/E-permits/E-permits-Application-Guide)
- Denver Board of Public Health & Environment. (2022, June 21). *Rules and regulations governing hearings before the Board of Public Health & Environment*. City and County of Denver. [Hearing and variance rules](https://denvergov.org/files/assets/public/v/1/public-health-and-environment/documents/bphe/rules-regulations_governinghearings_beforeboardofpublichealthandenvironment_6.21.22.pdf)
- Denver Department of Public Health & Environment. (n.d.). *Board of Public Health & Environment*. City and County of Denver. [Variance filing instructions](https://denvergov.org/Government/Agencies-Departments-Offices/Agencies-Departments-Offices-Directory/Public-Health-Environment/About-Us/Board-of-Public-Health-Environment)
- Denver Clerk and Recorder, Elections Division. (n.d.). *Election data and maps*. City and County of Denver. [City Council district boundaries](https://denvergov.org/Government/Agencies-Departments-Offices/Agencies-Departments-Offices-Directory/Denver-Clerk-and-Recorder/Elections-Division/Election-Data-and-Maps)
- Personal communication, December 8, 2026.

## Limitations

- **Zoning assumes a syringe program counts as a "Dental / Medical Office or Clinic."** The zones come from the code's use tables, but CPD has not confirmed that use category. About half of the candidate acres are industrial (I-A, I-B): allowed by the code, but not always practical for clients, so the map shades them blue and they can be switched off.
- **Measurement method is unconfirmed.** Buffers are drawn from school campus outlines where mapped and from geocoded points otherwise. CPD may measure property line to property line.
- **Point accuracy:** childcare centers are geocoded addresses. A site within roughly 50–100 ft of a buffer edge should be treated as borderline (the map flags these).
- **School review:** every school-list record was screened against § 24-157(c) (see METHODOLOGY §3). Private schools without evidence of closure were kept, not individually confirmed as open.
- **Data currency:** each build pulls the latest data. The state childcare snapshot is dated December 2025, and the Denver layers were updated in 2026.

## License

Code: MIT (see [LICENSE](LICENSE)). Data belongs to its publishers and is used under their open-data terms.
