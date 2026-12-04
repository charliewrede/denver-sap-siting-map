"""
Headless-Chrome test suite for the interactive map (docs/index.html).

What it does
  * Builds a throwaway copy of the page with a test script injected (the real site is
    never modified) and runs it in headless Google Chrome.
  * Functional tests: location-check verdicts at known points, every layer switch, every
    info panel, every basemap, every council district, table sorting, the live geocoder,
    and mouse tests over each kind of area and a site dot: hover highlights and opens nothing,
    click opens the right popup (the same pattern as the DPS and Gateway2Work maps).
  * Stress test: 400 random points across Denver; the in-browser verdict must match the
    answer computed in Python from the full-precision exported polygons.
  * Fails on any JavaScript error.

Run from the repo root:   python tests/browser_test.py
Needs Google Chrome installed (path auto-detected on macOS / Linux, or set CHROME=...).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import geopandas as gpd
import numpy as np
from shapely import make_valid
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs" / "index.html"
DATA = ROOT / "docs" / "data"
F = "EPSG:2232"

CANDIDATES = [os.environ.get("CHROME", ""),
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              shutil.which("google-chrome") or "", shutil.which("chromium") or "",
              shutil.which("chromium-browser") or ""]
CHROME = next((c for c in CANDIDATES if c and Path(c).exists()), None)

VERDICT = {"excl": "Off-limits", "elig": "Candidate area", "rev": "Possible",
           "gray": "Clear of 1,000 ft, wrong zoning", "outside": "Outside Denver"}


def ground_truth(n_stress=400):
    den = gpd.read_file(ROOT / "data" / "raw" / "county.geojson")
    den = make_valid(den[den.COUNTY == "Denver"].to_crs(F).union_all()).buffer(0)
    L = lambda f: gpd.read_file(DATA / f"{f}.geojson").to_crs(F).geometry.make_valid().buffer(0).union_all()
    ex, el, rv = L("exclusion_zone_1000ft"), L("eligible_areas"), L("eligible_needs_zoning_review")
    rng = np.random.default_rng(11)
    minx, miny, maxx, maxy = den.bounds
    pts = []
    while len(pts) < n_stress:
        p = Point(rng.uniform(minx, maxx), rng.uniform(miny, maxy))
        b = p.buffer(25)   # web layers are simplified ~4 ft: skip points near a class edge
        if not den.contains(b):
            continue
        cls = None
        for k, g in (("excl", ex), ("elig", el), ("rev", rv)):
            if g.contains(b):
                cls = k
                break
            if g.intersects(b):
                cls = "edge"
                break
        if cls != "edge":
            pts.append((p, cls or "gray"))
    ll = gpd.GeoSeries([p for p, _ in pts], crs=F).to_crs(4326)
    stress = [[round(q.y, 7), round(q.x, 7), VERDICT[c]] for q, (_, c) in zip(ll, pts)]
    known = {}
    for la, lo, v in stress:
        k = next(k for k, val in VERDICT.items() if val == v)
        known.setdefault(k, [la, lo])
    known["outside"] = [39.70, -105.10]   # Lakewood
    known["hrac"] = [39.728930, -104.985938]   # HRAC (variance site): expect off-limits
    return known, stress


HARNESS = r"""
<script>
window.__errs=[]; window.addEventListener('error',e=>__errs.push(String(e.message)));
const T=(ok,msg)=>console.log((ok?'TEST PASS ':'TEST FAIL ')+msg);
setTimeout(async()=>{ try{
  const K=__KNOWN__, EXP=__EXP__, S=__STRESS__;
  for(const k in K){ check(K[k][0],K[k][1]); const v=document.querySelector('#result .verdict').textContent;
    const want = k==='hrac' ? 'Off-limits' : EXP[k]; T(v.startsWith(want), `verdict ${k}: ${v.slice(0,45)}`); }
  const cbs=[...document.querySelectorAll('#layers input[type=checkbox]')];
  const count=()=>{let n=0; map.eachLayer(()=>n++); return n;};
  const n0=count(); cbs.forEach(c=>c.click()); cbs.forEach(c=>c.click());
  T(count()===n0, `${cbs.length} layer switches toggle off/on cleanly`);
  const infos=[...document.querySelectorAll('.info')]; let ok=0;
  infos.forEach(b=>{ b.click(); const d=b.closest('.lrow').querySelector('.def');
    if(getComputedStyle(d).display==='block' && /Why it matters/.test(d.textContent)) ok++; b.click(); });
  T(ok===infos.length, `info panels: ${ok}/${infos.length}`);
  for(const b of document.querySelectorAll('#basemaps button')){ b.click(); await new Promise(r=>setTimeout(r,200));
    let t=0; map.eachLayer(l=>{ if(l instanceof L.TileLayer) t++; }); T(t>=1, `basemap ${b.dataset.b}`); }
  let dOk=0; for(let d=1; d<=11; d++){ selectDistrict(d); if(document.querySelector('#dtable tr.d.on')?.dataset.d==String(d)) dOk++; selectDistrict(d); }
  T(dOk===11, `council districts select/zoom: ${dOk}/11`);
  document.querySelectorAll('#dtable th').forEach(th=>{ th.click(); th.click(); });
  T(document.querySelectorAll('#dtable tr.d').length===11, 'district table sorts');
  try{ await geocode('1437 Bannock St, Denver, CO'); T(/bannock/i.test(document.querySelector('#result .row b').textContent), 'live geocoder'); }
  catch(e){ T(false, 'geocoder '+e); }
  // mouse events at the screen pixel of known features: hover must open nothing, click must open the popup
  const wait = ms=>new Promise(r=>setTimeout(r,ms));
  const popHead = ()=>{ const h=[...document.querySelectorAll('.leaflet-popup.hpop .hh')].pop(); return h?h.textContent:'(none)'; };
  let hoverPops = 0;
  const hov = async ll=>{ map.closePopup(); map.setView(ll, 16, {animate:false}); await wait(200);
    const p=map.latLngToContainerPoint(ll), r=map.getContainer().getBoundingClientRect();
    const x=r.left+p.x, y=r.top+p.y, el=document.elementFromPoint(x,y), o={clientX:x,clientY:y,bubbles:true,cancelable:true,view:window};
    for(const t of ['mouseover','mousemove']) el.dispatchEvent(new MouseEvent(t,o));
    await wait(100); if(popHead()!=='(none)') hoverPops++;
    for(const t of ['mousedown','mouseup','click']) el.dispatchEvent(new MouseEvent(t,o));
    await wait(150); return popHead(); };
  const siteGroups=[...Object.values(siteLayers), saps];
  siteGroups.forEach(g=>map.removeLayer(g));
  const HOV={excl:'Off-limits', elig:'Candidate area', rev:'Possible', gray:'Clear of 1,000 ft'};
  for(const k in HOV){ const got = await hov(L.latLng(K[k][0],K[k][1])); T(got.startsWith(HOV[k]), `click popup ${k}: ${got}`); }
  siteGroups.forEach(g=>g.addTo(map));
  const sf = D.sites.features.find(f=>f.properties.inside_denver);
  const got = await hov(L.latLng(sf.geometry.coordinates[1], sf.geometry.coordinates[0]));
  T(!/^\(none\)|^Off-limits|^Candidate|^Possible|^Clear/.test(got), `click popup site dot: ${got}`);
  T(hoverPops===0, `hovering opens no popup (${hoverPops} opened)`);
  map.closePopup(); checkLayer.clearLayers(); const before=document.querySelector('#result').innerHTML;
  map.fire('click', {latlng:L.latLng(K.elig[0],K.elig[1])}); await wait(100);
  T(checkLayer.getLayers().length===0 && document.querySelector('#result').innerHTML===before, 'map click no longer runs a location check');
  let bad=[], thrown=0;
  for(const [la,lo,want] of S){ try{ check(la,lo); const v=document.querySelector('#result .verdict').textContent;
      if(!v.startsWith(want)) bad.push(`${la},${lo} want ${want} got ${v.slice(0,30)}`);} catch(e){ thrown++; bad.push('THROW '+e.message); } }
  T(bad.length===0, `stress: ${S.length} random points, ${bad.length} mismatches, ${thrown} exceptions`);
  bad.slice(0,5).forEach(b=>console.log('TEST INFO '+b));
  T(__errs.length===0, `no JavaScript errors ${__errs.join(' | ')}`);
 }catch(e){ T(false,'harness crashed: '+e.stack); }
 console.log('TEST DONE'); }, 1500);
</script>
"""


def main():
    if not CHROME:
        print("Google Chrome not found; set CHROME=/path/to/chrome")
        return 2
    known, stress = ground_truth()
    print("stress-point classes:", dict(Counter(v for *_, v in stress)))
    html = SITE.read_text(encoding="utf-8")
    inj = (HARNESS.replace("__KNOWN__", json.dumps(known)).replace("__EXP__", json.dumps(VERDICT))
           .replace("__STRESS__", json.dumps(stress)))
    tmp = Path(tempfile.mkdtemp(prefix="sap_test_"))
    page = tmp / "test.html"
    page.write_text(html.replace("</body>", inj + "</body>"), encoding="utf-8")
    out = subprocess.run([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={tmp/'prof'}",
                          "--enable-logging=stderr", "--v=0", "--virtual-time-budget=60000",
                          "--window-size=1400,900", "--dump-dom", page.as_uri()],
                         capture_output=True, text=True, timeout=300)
    lines = [re.sub(r'^.*CONSOLE:\d+\] "|", source:.*$', "", l)
             for l in out.stderr.splitlines() if "CONSOLE" in l and "TEST" in l]
    print("\n".join(lines))
    shutil.rmtree(tmp, ignore_errors=True)
    failed = [l for l in lines if l.startswith("TEST FAIL")]
    done = any("TEST DONE" in l for l in lines)
    print(f"\n{'ALL BROWSER TESTS PASSED' if done and not failed else 'BROWSER TESTS FAILED'}")
    return 0 if done and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
