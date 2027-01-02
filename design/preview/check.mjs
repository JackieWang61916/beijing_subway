// Run with node design/preview/check.mjs. No browser, registry or network access.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {runInThisContext} from 'node:vm';
const read = name => readFileSync(new URL(name,import.meta.url), 'utf8');
const original = name => JSON.parse(read('../../apps/mobile/assets/' + name + '.json'));
const component = read('../components/metro-engine.html');
const bundle = JSON.parse(gunzipSync(Buffer.from(component.match(/id="metro-offline">([^<]+)/)[1],'base64')));
const official = original('official_operator_map');
assert.equal(bundle.map.length, official.lines.length);
for (const [i,line] of official.lines.entries()) {
  const rendered = bundle.map[i];
  assert.equal(rendered.color, '#' + Number(line.sourceAttributes.lc).toString(16).padStart(6,'0'));
  assert.deepEqual(rendered.points.map(p=>p.slice(0,2)),line.schematicGeometry.map(v=>[v.x,v.y]));
  assert.equal(rendered.points.filter(p=>p.length===3).length,line.stations.length);
  assert.equal(rendered.loop,['02','10'].includes(line.lineCode) && line.sourceAttributes.loop==='true');
}
assert.deepEqual(bundle.network,original('beijing_route_candidate'));
const schedule=original('network_timetable');
for(const [key,file] of Object.entries({
  "stationReference": "line9_weekend_reference",
  "loopReference": "line10_loop_reference",
  "transferReference": "network_transfer_reference",
  "departureReference": "line13_airport_reference",
  "minuteReference": "network_minute_reference",
  "platformEvidence": "platform_evidence"
})) schedule[key]=original(file);
assert.deepEqual(bundle.timetable,schedule);
assert.equal(bundle.map.length,29);
const lookup=read('../components/metro-lookup.html');
for(const [,script]of lookup.matchAll(/<script>([\s\S]*?)<\/script>/g))new Function(script);
for(const name of ['09-departures','10-first-last','11-cutoffs','12-walk']){
 const html=read('../'+name+'.html');
 assert.ok(html.includes('data-scene="'+name.slice(3)+'"')&&html.includes('metro-review-data')&&html.includes('metro-lookup'));
}
const review=read('../components/metro-review-data.html');
const payload=JSON.parse(gunzipSync(Buffer.from(review.match(/id="mm-lookup-data">([^<]+)/)[1],'base64')));
assert.equal(payload.departures.reference,JSON.parse(read('../../data/sources/boundaries_2027-01-02/summary.json')).assetSha256['platform_evidence.json']);
assert.equal(payload.departures.columns.length,2114);
assert.equal(Object.keys(payload.departures.published).length,4168);
assert.deepEqual(payload.departures.published['L1-BT|复兴门|西行|1'].slice(0,3),[308,1435,1414]);
globalThis.self = globalThis;
runInThisContext(component.match(/id="metro-engine">([\s\S]+?)<\/script>/)[1]);
const load = time => JSON.parse(mmLoad(JSON.stringify(bundle.network),time ? JSON.stringify(bundle.timetable) : ''));
const info=load(true);
const get = name => info.groups.find(g=>g.name===name)?.key;
const plan = (a,b,day=1,time=465,pad=0,walk=5) => JSON.parse(mmPlan(get(a),get(b),day,time,pad,walk));
assert.equal(info.asOf,bundle.network.asOf);
assert.equal(info.available,true);
assert.equal(info.groups.length,payload.matrix.stations.length);
assert.equal(info.groups.length,440);
assert.equal(info.groups.some(g=>g.lines.includes('L22')),true);
assert.equal(get('八角游乐园'),undefined);
assert.equal(info.groups.filter(g=>g.name==='九龙山').length,1);
const stations = JSON.parse(mmServices(get('西单'),1));
assert.ok(stations.length===2 && stations.every(s=>s.rows.length>=2));
assert.ok(stations.every(s=>s.rows.every(r=>r.first<=r.last&&r.next)));
const trip = plan('六道口','望京');
assert.equal(trip.timed[0].legs[0].line,'L15');
assert.ok(trip.timed[0].legs[0].names.includes('北沙滩'));
assert.equal(plan('苹果园','燕山').fewest.changes,3);
assert.equal(plan('苹果园','燕山').fewest.stops,34);
assert.equal(plan('沙河','九龙山').timed[0].stops,27);
assert.ok(plan('2号航站楼','万寿寺').timed[0].legs.some(l=>l.to==='三元桥'));
const dest = plan('北京南站','国贸');
assert.ok(dest.timed.length>=2);
assert.equal(dest.timed[0].legs.at(-1).to,'国贸');
assert.equal(plan('国贸','北京南站',6,600,120,3).timed[0].legs.at(-1).to,'北京南站');
assert.equal(plan('北京南站','国贸',1,1439).timed.length,0);
assert.equal(plan('西单','西单').timed.length,0);
assert.equal(load(false).available,false);
const fallback=plan('西单','国贸');
assert.equal(fallback.timed.length,0);
assert.equal(fallback.fewest.changes,0);
console.log('Verified source parity, route engine, transfers, service clocks, late trip and fallback.',info.groups.length,'groups');


const evaluateComponent = file => {
  const text=read('../components/'+file+'.html');
  runInThisContext(text.match(/<script>([\s\S]*?)<\/script>/)[1]);
};
evaluateComponent('metro-map');
const atlas=MetroRail.atlas(bundle.map,info.groups);
assert.equal(atlas.lines.length,official.lines.length);
for(const option of [...dest.timed,dest.fewest,...trip.timed]){
  const overlay=atlas.overlay(option);
  assert.equal(overlay.length, option.legs.filter(l=>!l.walk).length);
  for (const {points,line} of overlay){
    assert.ok(points.length>1);
    assert.ok(points.every(p=>line.points.includes(p)));
  }
}
assert.ok(atlas.stations.find(p=>p.name==='西单').members.length>=2);
assert.ok(!atlas.stations.find(p=>p.name==='八角游乐园').members.some(s=>s.key));
console.log('Map geometry, transfer markers and closed-station selection verified.');


const shots=['01-home','02-picker','03-options','04-itinerary','05-station','06-settings','07-fewest','08-last-train'];
for (const name of shots){
  const s=read('../'+name+'.html');
  assert.ok(s.includes('data-scene="'+name.slice(3)+'"'));
  for(const module of ['metro-engine','metro-map','metro-ui']) assert.ok(s.includes('name="'+module+'"'));
}
const ui = read('../components/metro-ui.html');
const scripts=Array.from(ui.matchAll(/<script>([\s\S]*?)<\/script>/g));
assert.ok(scripts.length);
for(const [,script] of scripts) new Function(script);
assert.ok(!/\bfetch\(|https?:\/\//i.test(ui),'UI must not fetch online data.');
console.log('Verified all 12 ScreenBench entries, lookup data and scripts.');


// Compare the first eight screens' Dart results with the independently generated lookup.
const readerRanges=new Map();
for(const c of payload.departures.columns){
  for(const day of [1,5,6,7].filter(d=>c.days.includes(d))){
    const key=[c.lineId,c.station,c.direction,day].join('|');
    assert.ok(!readerRanges.has(key),key);
    readerRanges.set(key,[c.times[0][0],c.times.at(-1)[0]]);
  }
}
assert.equal(readerRanges.size,4272);
// Both T3 labels map to one T3 → T2 departure column in the app, while the
// lookup retains both labelled directions for tracing original event IDs.
for (const day of [1,5,6,7]){
  const both=payload.departures.columns.filter(c=>c.node==='CAE:code:9827'&&c.days.includes(day));
  assert.equal(both.length,2);
  const series=c=>c.times.map(([t,,path])=>[t,payload.departures.paths[path][0]]);
  assert.deepEqual(series(both[0]),series(both[1]));
  assert.ok(series(both[0]).every(([,next])=>next==='2号航站楼'));
  const out='CAE|3号航站楼|出城|'+day;
  assert.deepEqual(readerRanges.get(out),readerRanges.get('CAE|3号航站楼|进城|'+day));
  assert.ok(readerRanges.delete(out));
}
// Check every boardable group against the original map and all four UI service days.
load(true);
for (const group of info.groups) {
  for (const id of group.lines) {
    assert.ok(atlas.stations.some(p => p.name===group.name && p.members.some(m => m.key===group.key && m.line===id)),group.name+' '+id);
  }
  for (const day of [1,5,6,7]) {
    const timetable=JSON.parse(mmServices(group.key,day));
    assert.deepEqual(timetable.map(t=>t.line),group.lines);
    for(const service of timetable){
      for(const dir of new Set(service.rows.map(r=>r.direction))){
        const candidates=service.rows.filter(r=>r.direction===dir);
        const key=[service.line,group.name,dir,day].join('|');
        assert.deepEqual(readerRanges.get(key),[Math.min(...candidates.map(c=>c.first)),Math.max(...candidates.map(c=>c.last))],key);
        readerRanges.delete(key);
      }
    }
    assert.ok(timetable.every(t=>t.rows.every(r=>Number.isInteger(r.first)&&r.first<=r.last&&r.next)));
  }
}
assert.equal(readerRanges.size,0,'all 4,272 boardable direction and day combinations must match');
const ties=plan('六道口','车公庄',6,465,60);
assert.deepEqual(ties.timed.slice(0,2).map(t=>t.time),[2400,2400]);
// Native TimetableOption ranks equal-duration, equal-change trips by walking time.
assert.deepEqual(ties.timed.slice(0,2).map(t=>[t.changes,t.walk]),[[3,330],[3,480]]);
assert.ok(ties.timed[0].via.includes('蓟门桥')&&ties.timed[1].via.includes('西土城'));
for(const [from,to] of [['北京南站','国贸'],['六道口','车公庄'],['2号航站楼','万寿寺'],['沙河','九龙山'],['苹果园','燕山']]){
  const plans=plan(from,to);
  for (const result of [...plans.timed,plans.fewest]) {
    const runs=result.legs.filter(l=>!l.walk), overlay=atlas.overlay(result);
    assert.equal(overlay.length,runs.length,from+' '+to);
    runs.forEach((leg,i)=>{
      assert.equal(overlay[i].line.id,leg.line);
      assert.equal(overlay[i].points[0][2],leg.from);
      assert.equal(overlay[i].points.at(-1)[2],leg.to);
    });
  }
}
console.log('Verified all 4 service-day groups and 5 cross-city itinerary families.');


// Line names stay white on the original route colors, including light lines.
const palette = read('../tokens.css');
assert.match(palette,/--mm-line-text\s*:\s*#ffffff\s*;/i,'one pure white line label color');
for (const selector of ['.mm-badge', '.mm-ribbon>span']) {
  const declaration=palette.split(selector+'{')[1]?.split('}')[0] || '';
  assert.ok(declaration.includes('color:var(--mm-line-text)') && declaration.includes('background:var(--lc)'),selector);
}
assert.ok(!ui.includes('--lt:'));
assert.ok(ui.includes('mm-badge mm-nav-name'),'line picker must include colored badges');
assert.ok(ui.includes("g.lines.map(id=>badge(id))"),'unverified transfer choices use the same badges');
const transferFills=[];
const ctx=new Proxy({
  measureText:t=>({width:Array.from(t).length*10}),
  fillText(t){if(atlas.lines.some(l=>l.name.split('/')[0]===t))transferFills.push([t,this.fillStyle]);}
},{get:(o,k)=>o[k]??(()=>{})});
globalThis.devicePixelRatio=2;
const canvas={clientHeight:480,clientWidth:390,getContext:()=>ctx,setAttribute(){}};
for(const route of [dest.timed[0],dest.fewest,ties.timed[0],ties.timed[1]]) {
  const endpoints=[route.legs[0].from,route.legs.at(-1).to].map(n=>info.groups.find(g=>g.name===n));
  MetroRail.mount(canvas,atlas,{trip:route,origin:endpoints[0],destination:endpoints[1],mode:'trip'});
}
assert.ok(transferFills.length>=4,'expected map transfer tags');
assert.ok(transferFills.every(([_,fill])=>fill.toLowerCase()==='#ffffff'),JSON.stringify(transferFills));
console.log('White line names verified in CSS and',transferFills.length,'canvas transfer labels.');


// The UI uses the Waylight palette; line and station colors remain data driven.
const mapScript=read('../components/metro-map.html');
assert.ok(!/--mm-lime|--dz-lime|#dbee4c\b/i.test(palette+mapScript),'remove lime controls and station halo');
for (const color of ['#edf1f7','#4d679b','#202b3b','#bac8e4']) {
  assert.ok(palette.toLowerCase().includes(color),'missing Waylight color '+color);
}
assert.ok(palette.includes('--mm-line-text:#FFFFFF;'));
console.log('Verified mist palette and unchanged white line labels.');
