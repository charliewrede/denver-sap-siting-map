// Real-mouse test via the Chrome DevTools Protocol (Input.dispatchMouseEvent).
// Unlike synthetic DOM events, CDP mouse input goes through Chrome's real hit-testing and
// generates mouseover/mousemove/click exactly as a physical mouse would.
// Expected behavior (same as the DPS and Gateway2Work maps): hovering highlights the feature
// and opens nothing; clicking opens the feature's popup.
//   node tests/real_mouse_test.mjs [url]
import { spawn } from 'node:child_process';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const URL_ = process.argv[2] || 'https://charliewrede.github.io/denver-sap-siting-map/';
const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const port = 9300 + Math.floor(Math.random() * 500);
const prof = mkdtempSync(join(tmpdir(), 'sap-cdp-'));
const chrome = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`,
  '--window-size=1400,900', '--disable-gpu', 'about:blank'], { stdio: 'ignore' });
const sleep = ms => new Promise(r => setTimeout(r, ms));
let ws, id = 0; const pending = new Map();
const send = (method, params = {}) => new Promise(res => { const i = ++id; pending.set(i, res); ws.send(JSON.stringify({ id: i, method, params })); });
const evaluate = async expr => (await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;
let fails = 0; const T = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails++; };

try {
  let targets;
  for (let i = 0; i < 50; i++) { try { targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); break; } catch { await sleep(200); } }
  const page = targets.find(t => t.type === 'page');
  ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise(r => ws.addEventListener('open', r));
  ws.addEventListener('message', ev => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } });
  await send('Runtime.enable'); await send('Page.enable');
  const errors = []; ws.addEventListener('message', ev => { const m = JSON.parse(ev.data); if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || 'error'); });
  await send('Page.navigate', { url: URL_ + (URL_.includes('?') ? '&' : '?') + 'nocache=' + Date.now() });
  for (let i = 0; i < 60; i++) { if (await evaluate("typeof map!=='undefined' && typeof hoverable==='function'")) break; await sleep(250); }
  T(await evaluate("typeof hoverable==='function'"), 'page loaded the map');
  await sleep(1500);

  // pick test points: one inside a candidate polygon, one inside a possible polygon, one off-limits, one site dot
  const pts = await evaluate(`(()=>{ const c2=f=>{const p=turf.pointOnFeature(f).geometry.coordinates; return [p[1],p[0]];};
    // a point well inside a polygon of this layer and in no other result layer
    const others = {eligible:[IDX.rev, IDX.excl], review:[IDX.elig, IDX.excl]};
    const big = (fc, key) => { for (const f of fc.features.slice().sort((a,b)=>(b.properties.acres||0)-(a.properties.acres||0))) {
        const p = turf.pointOnFeature(f); if (turf.booleanPointInPolygon(p, f) && !others[key].some(ix=>findIn(ix,p))) return f; } };
    const site = D.sites.features.find(f=>f.properties.inside_denver && f.properties.category==='Childcare center');
    const only = v => ({features:D.eligible.features.filter(f=>!!f.properties.industrial===v)});
    // zoning layer: a district that does not allow a clinic, clear of every result layer
    const zf = D.zoning.features.find(f=>{ if(f.properties.ZONE_DISTRICT!=='D-CV' && f.properties.medical_class!=='Not permitted') return false;
      const p=turf.pointOnFeature(f); return turf.booleanPointInPolygon(p,f) && findIn(IDX.zoning,p)===f && ![IDX.elig,IDX.rev,IDX.excl].some(ix=>findIn(ix,p)); });
    return {elig:c2(big(only(false),'eligible')), ind:c2(big(only(true),'eligible')), zoning:c2(zf), rev:c2(big(D.review,'review')), excl:[site.geometry.coordinates[1]+0.0012, site.geometry.coordinates[0]], site:[site.geometry.coordinates[1], site.geometry.coordinates[0]]}; })()`);
  const expect = { elig: 'Candidate area', ind: 'Candidate area — industrial', zoning: 'Medical office or clinic', rev: 'Possible', excl: 'Off-limits', site: 'Childcare center' };
  for (const k of Object.keys(expect)) {
    const xy = await evaluate(`(async()=>{ map.setView([${pts[k]}], 16, {animate:false}); await new Promise(r=>setTimeout(r,500));
      ${k==='site' ? '' : "Object.values(siteLayers).forEach(g=>map.removeLayer(g)); map.removeLayer(saps); Object.values(PROPS).forEach(g=>map.removeLayer(g));"}
      ${k==='site' ? "Object.values(siteLayers).forEach(g=>g.addTo(map)); saps.addTo(map);" : ''}
      ${k==='zoning' ? 'zoning.addTo(map);' : 'map.removeLayer(zoning);'}
      await new Promise(r=>setTimeout(r,200));
      const p=map.latLngToContainerPoint([${pts[k]}]), r=map.getContainer().getBoundingClientRect(); return [r.left+p.x, r.top+p.y]; })()`);
    // move the real mouse: away, then a few steps onto the target, like a hand would
    await evaluate('map.closePopup()');
    await send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: 5, y: 5 });
    for (let s = 1; s <= 6; s++) await send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: xy[0] - 30 + 5 * s, y: xy[1] });
    await sleep(250);
    const popHead = "(()=>{const h=[...document.querySelectorAll('.leaflet-popup.hpop .hh')].pop(); return h?h.textContent:'(none)';})()";
    const lit = await evaluate(k==='site' ? "siteMarkers.some(m=>m._r0 && m.getRadius()>m._r0)" : "!!polyR._hoveredLayer");
    const popOnHover = await evaluate(popHead);
    T(lit && popOnHover === '(none)', `hover over ${k} highlights it and opens no popup (highlighted=${lit}, popup=${popOnHover})`);
    for (const type of ['mousePressed', 'mouseReleased'])
      await send('Input.dispatchMouseEvent', { type, x: xy[0], y: xy[1], button: 'left', clickCount: 1 });
    await sleep(300);
    const head = await evaluate(popHead);
    if (process.env.DEBUG) console.log('  debug', k, JSON.stringify(await evaluate(`(()=>{const pt=turf.point([${pts[k][1]},${pts[k][0]}]);
      return {inElig:!!findIn(IDX.elig,pt), inRev:!!findIn(IDX.rev,pt), inExcl:!!findIn(IDX.excl,pt), hovered: polyR._hoveredLayer && polyR._hoveredLayer.feature && Object.keys(polyR._hoveredLayer.feature.properties).join(','), pops: document.querySelectorAll('.leaflet-popup.hpop').length};})()`)));
    T(head.startsWith(expect[k]) && (k!=='elig' || head==='Candidate area'), `click on ${k} opens popup: ${head}`);
    if (['elig','ind','rev','zoning'].includes(k)) {
      const body = await evaluate("[...document.querySelectorAll('.leaflet-popup.hpop .hb')].pop()?.innerText || ''");
      T(/medical office or clinic/i.test(body) && /source/i.test(body) && (await evaluate("([...document.querySelectorAll('.leaflet-popup.hpop .zi p')].pop()?.innerText||'').length")) > 20, `popup for ${k} describes the zoning, the rule and its source: ${body.replace(/\s+/g,' ').slice(0,260)}`);
    }
  }
  // buildings for sale: click a row in the list, then the marker itself
  await evaluate("Object.values(PROPS).forEach(g=>g.addTo(map)); medRings.addTo(map); map.closePopup()"); await sleep(200);
  const at = async sel => evaluate(`(()=>{const e=document.querySelector('${sel}'); if(e.closest('#side')) e.scrollIntoView({block:'center'}); const r=e.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2];})()`);
  const press = async ([x,y]) => { await send('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y }); for (const type of ['mousePressed', 'mouseReleased']) await send('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 }); await sleep(400); };
  const saleHead = "document.querySelector('.leaflet-popup.hpop .hh')?.textContent||''";
  await press(await at('#stable tr.r')); T(/^For (sale|lease)/.test(await evaluate(saleHead)), 'clicking a listing row opens its pop-up');
  await evaluate("map.closePopup()"); await sleep(400);
  const sxy = await evaluate("(()=>{const l=PROPS.lease.getLayers()[0]; map.setView(l.getLatLng(),17,{animate:false}); const p=map.latLngToContainerPoint(l.getLatLng()), r=map.getContainer().getBoundingClientRect(); return [r.left+p.x,r.top+p.y];})()");
  await sleep(300); await press(sxy); T((await evaluate(saleHead)) === 'For lease', 'clicking a lease marker opens its pop-up'); await evaluate("map.closePopup()");
  // zoning filter with a real keyboard and mouse: type a code, click the first zone, then clear
  const clickEl = async sel => { const [x, y] = await evaluate(`(()=>{const e=document.querySelector('${sel}'); e.scrollIntoView({block:'center'}); const r=e.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2];})()`);
    for (const type of ['mousePressed', 'mouseReleased']) await send('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 }); await sleep(400); };
  const total = await evaluate('AREAS.length');
  await clickEl('#zq'); await send('Input.insertText', { text: 'main street' }); await sleep(600);
  const n = await evaluate('[elig,ind,rev].reduce((s,g)=>s+g.getLayers().length,0)');
  T(n > 0 && n < total && await evaluate("zRows.every(r=>/(^|-)MS-/.test(r.zone))"), `typing "main street" leaves ${n} of ${total} areas`);
  await clickEl('#ztable tr.r');
  T(await evaluate("!!FILT.zone && [elig,ind,rev].every(g=>g.getLayers().every(l=>l.feature.properties.zones===FILT.zone))"), `clicking a zone row shows only that zone: ${await evaluate('FILT.zone')}`);
  await clickEl('#aopen');
  T(await evaluate("document.querySelectorAll('#atable tr.r').length===aRows.length && aRows.length>0"), 'the area table opens');
  await clickEl('#atable tr.r');
  T((await evaluate("document.querySelector('.leaflet-popup.hpop .zi i')?.textContent||''")) === await evaluate('FILT.zone'), 'clicking an area row opens its pop-up');
  await clickEl('.zchip button');
  T(await evaluate("[elig,ind,rev].reduce((s,g)=>s+g.getLayers().length,0)") === total, 'Clear on the map brings every area back');
  T(errors.length === 0, `no JS exceptions ${errors.join(' | ')}`);
} catch (e) { console.log('FAIL harness: ' + e.stack); fails++; }
finally { try { ws?.close(); } catch {} chrome.kill(); }
console.log(fails ? `${fails} FAILED` : 'ALL REAL-MOUSE TESTS PASSED');
process.exit(fails ? 1 : 0);
