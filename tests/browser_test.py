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
import pandas as pd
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
  T([...Object.values(PROPS),medRings].every(g=>map.hasLayer(g)) && ![...Object.values(ctxLayers),overdose].some(g=>map.hasLayer(g)), `map opens with all 5 listing layers on and all background layers off (${[...Object.values(PROPS),medRings].map(g=>g.getLayers().length)})`);
  { const on=()=>[council,dlabels].map(l=>map.hasLayer(l)).join(), a=on(); setLayer('council',true); const b=on(); setLayer('council',false); const c=on(); selectDistrict(3); const d=on(); selectDistrict(3); setLayer('council',false);
    T([a,b,c,d].join('|')==='false,false|true,true|false,false|true,true', `council districts start off, switch on and off, and turn on when a district is picked (${[a,b,c,d].join('|')})`); }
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
  await wait(800);   // let the address search finish its zoom, or it undoes the first setView below
  let hoverPops = 0;
  const hov = async ll=>{ map.closePopup(); map.setView(ll, 16, {animate:false}); await wait(200);
    const p=map.latLngToContainerPoint(ll), r=map.getContainer().getBoundingClientRect();
    const x=r.left+p.x, y=r.top+p.y, el=document.elementFromPoint(x,y)||(()=>{throw new Error(`no element at ${x},${y}; map ${r.left},${r.top},${r.width},${r.height}; window ${innerWidth}x${innerHeight}; scroll ${scrollX},${scrollY}`)})(), o={clientX:x,clientY:y,bubbles:true,cancelable:true,view:window};
    for(const t of ['mouseover','mousemove']) el.dispatchEvent(new MouseEvent(t,o));
    await wait(100); if(popHead()!=='(none)') hoverPops++;
    for(const t of ['mousedown','mouseup','click']) el.dispatchEvent(new MouseEvent(t,o));
    await wait(150); return popHead(); };
  const siteGroups=[...Object.values(siteLayers), saps, ...Object.values(PROPS)];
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
  // zoning filter: every type must show exactly the areas and acres in the exported data
  const FT=__FILTER__, near=(a,b)=>Math.abs(a-b)<0.02; let fBad=[];
  const shown=()=>[elig,ind,rev].map(g=>g.getLayers().reduce((s,l)=>s+l.feature.properties.acres,0));
  const num=g=>g.getLayers().length, full=[elig,ind,rev,zoning].map(num), setF=(q,t,z)=>{ FILT.q=q; FILT.type=t||''; FILT.zone=z||null; applyFilter(); };
  for(const t in FT.types){ setF('',t); const [a,b,c]=shown(), w=FT.types[t];
    if(!near(a+b,w[0])||!near(c,w[1])||num(elig)+num(ind)+num(rev)!==w[2]) fBad.push(`${t}: ${a+b},${c} want ${w}`); }
  T(!fBad.length && document.querySelectorAll('#zt option').length===FT.n_types+1, `zoning filter: ${Object.keys(FT.types).length} types match the exported data ${fBad.join(' | ')}`);
  const zonesFor=q=>{ setF(q); return zRows.map(r=>r.zone).sort().join(' '); };
  T(zonesFor('I-MX')==='I-MX-12 I-MX-3 I-MX-5 I-MX-8', `search I-MX: ${zonesFor('I-MX')}`);
  T(zonesFor('cmx3')==='C-MX-3', `search cmx3: ${zonesFor('cmx3')}`);
  T(!/30/.test(zonesFor('mixed use 3')) && /C-MX-3/.test(zonesFor('mixed use 3')), 'search "mixed use 3" does not return 30-story zones');
  T(zonesFor('hotels').length>0 && useDesc, `search falls back to descriptions: hotels -> ${zonesFor('hotels')}`);
  const pudN=D.review.features.find(f=>f.properties.pud).properties.pud; setF('PUD '+pudN);
  T(num(rev)>0 && rev.getLayers().every(l=>l.feature.properties.pud===pudN), `search one PUD by number: ${num(rev)} area(s)`);
  setF('zzqq'); T(/No zoning matches/.test(zmsg.textContent) && num(rev)===0, 'no match shows a message');
  setF('single unit'); T(!!document.getElementById('zshow') && zRows.length>0, 'zones with no candidate land say so');
  document.getElementById('zshow').click(); T(map.hasLayer(zoning) && num(zoning)>0 && num(zoning)<full[3], `and can be shown on the zoning layer (${num(zoning)} polygons)`);
  setLayer('zoning', false); setF('zzqq');
  siteGroups.forEach(g=>map.removeLayer(g));
  const hid=await hov(L.latLng(K.elig[0],K.elig[1])); T(hid.startsWith('Candidate area'), `clicking filtered-out land still tells the truth: ${hid}`);
  siteGroups.forEach(g=>g.addTo(map));
  const n1=document.querySelector('#result').innerHTML; check(K.elig[0],K.elig[1]); T(document.querySelector('#result .verdict').textContent.startsWith('Candidate'), 'address check ignores the filter');
  setF('','Main street'); setAreas(true);
  T(document.querySelectorAll('#atable tr.r').length===aRows.length && aRows.length===FT.types['Main street'][2], `area table lists ${aRows.length} Main street areas`);
  document.querySelector('#atable th[data-k=acres]').click(); T(aRows[0].acres<=aRows[aRows.length-1].acres, 'area table sorts');
  setLayer('elig',false); document.querySelector('#atable th[data-k=status]').click(); document.querySelector('#atable tr.r').click(); await wait(200);
  T(map.hasLayer(elig) && popHead().startsWith('Candidate area'), `area row opens its pop-up: ${popHead()}`);
  setAreas(false); clearFilter(); map.closePopup();
  // property listings
  const pf=D.props.features, nP=()=>Object.values(PROPS).reduce((n,g)=>n+num(g),0), inA=(f,ix)=>findIn(ix,f);
  T(pf.length===nP() && pf.every(f=>!inA(f,IDX.excl) && inA(f, f.properties.tier==='candidate' ? IDX.elig : IDX.rev)?.properties.zones===f.properties.zones), `all ${pf.length} listings sit in the zone and tier they name`);
  for(const [d,w] of [['sale','For sale'],['lease','For lease']]){ document.querySelector(`#sdeal [data-d=${d}]`).click();
    T(nP()===pf.filter(f=>f.properties.deal===d).length && document.querySelectorAll('#stable tr.r').length===nP(), `${d} button shows ${nP()} listings`);
    document.querySelector('#stable th[data-k=cost]').click(); document.querySelector('#stable tr.r').click(); await wait(200); T(popHead().startsWith(w), `${d} row opens its pop-up: ${popHead()}`); map.closePopup(); }
  document.querySelector('#sdeal [data-d=""]').click();
  setF('','Main street'); T(nP()>0 && nP()<pf.length && Object.values(PROPS).every(g=>g.getLayers().every(l=>typeOf(l.feature.properties.zones)==='Main street')), `zoning filter also filters listings (${nP()} on main streets)`); clearFilter();
  sfit.value='Medical now or before'; sfit.onchange(); T(nP()===num(medRings) && nP()>0, `medical menu matches the gold rings (${nP()})`); sfit.value=''; sfit.onchange();
  T(pf.every(f=>!/undefined|NaN|null/.test(propCard(f.properties))), 'every listing pop-up is complete');
  for(const k in ctxLayers){ setLayer(k,true); const a=ctxLayers[k].getLayers(); a[0].openPopup(); await wait(60); T(a.length===D.ctx[k].length && a.length>5 && popHead()===CTX[k].t, `layer ${k}: ${a.length} points, pop-up ${popHead()}`); map.closePopup(); setLayer(k,false); }
  setLayer('overdose',true); T(D.overdose.features.every(f=>f.properties.rate==null || f.properties.rate>=0) && num(overdose)>150, `overdose layer: ${num(overdose)} tracts`); setLayer('overdose',false);
  T([elig,ind,rev,zoning].map(num).join()===full.join() && !document.querySelector('.zchip'), 'clearing the filter restores every area');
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


def filter_truth():
    """Acres and area counts per zoning type, straight from the exported files."""
    use = pd.read_csv(DATA / "zoning_medical_use.csv", keep_default_na=False).set_index("zone_district").zone_type
    el, rv = (gpd.read_file(DATA / f"{f}.geojson") for f in ("eligible_areas", "eligible_needs_zoning_review"))
    el["t"], rv["t"] = el.zones.map(use), rv.zones.map(use)
    return {"n_types": int(use.nunique()),
            "types": {t: [round(float(el[el.t == t].acres.sum()), 3), round(float(rv[rv.t == t].acres.sum()), 3),
                          int((el.t == t).sum() + (rv.t == t).sum())] for t in sorted(use.unique())}}


def main():
    if not CHROME:
        print("Google Chrome not found; set CHROME=/path/to/chrome")
        return 2
    known, stress = ground_truth()
    print("stress-point classes:", dict(Counter(v for *_, v in stress)))
    html = SITE.read_text(encoding="utf-8")
    inj = (HARNESS.replace("__KNOWN__", json.dumps(known)).replace("__EXP__", json.dumps(VERDICT))
           .replace("__STRESS__", json.dumps(stress)).replace("__FILTER__", json.dumps(filter_truth())))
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
