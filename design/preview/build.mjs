// Bundle the same inputs used by Flutter. ScreenBench previews have no network access.
import {execFileSync} from 'node:child_process';
import {existsSync, readFileSync, writeFileSync, mkdirSync, mkdtempSync, unlinkSync, rmdirSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,resolve,delimiter} from 'node:path';
import {fileURLToPath} from 'node:url';
import {gzipSync} from 'node:zlib';
const here = fileURLToPath(new URL('.',import.meta.url));
const root = resolve(here,'../..');
const source = name => JSON.parse(readFileSync(join(root,'apps/mobile/assets',name+'.json'),'utf8'));
const network=source('beijing_route_candidate'), timetable=source('network_timetable');
const supplements={
  "stationReference": "line9_weekend_reference",
  "loopReference": "line10_loop_reference",
  "transferReference": "network_transfer_reference",
  "departureReference": "line13_airport_reference",
  "minuteReference": "network_minute_reference",
  "platformEvidence": "platform_evidence"
};
for(const [name,asset] of Object.entries(supplements))timetable[name]=source(asset);
const packages=join(root,'packages/metro_routing/.dart_tool/package_config.json');
if(!existsSync(packages))throw Error('先在 packages/metro_routing 下运行 dart pub get');
const map=source('official_operator_map').lines.map(l=>{
  const line=network.lines.find(n=>n.name.replaceAll('/','')===l.lineName);
  if (!line) throw Error('Line mapping missing for '+l.lineName);
  const names = new Map(l.stations.map(s=>[s.sequenceIndex,s.stationName]));
  return {
    id:line.id,name:line.name,code:l.lineCode,
    color:'#'+Number(l.sourceAttributes.lc).toString(16).padStart(6,'0'),
    loop:['02','10'].includes(l.lineCode)&&l.sourceAttributes.loop==='true',
    points:l.schematicGeometry.map(({x,y,stationSequenceIndex:i})=>
      names.has(i)?[x,y,names.get(i)]:[x,y]),
  };
});
const data=gzipSync(JSON.stringify({network,timetable,map}),{level:9}).toString('base64');
// Windows' Flutter launcher is a .bat. Execute its SDK binary without a shell.
const sdk = process.platform === 'win32' ? (process.env.PATH || '').split(delimiter)
  .filter(Boolean).flatMap(dir=>[join(dir,'dart.exe'),join(dir,'cache/dart-sdk/bin/dart.exe')])
  .find(existsSync) : undefined;
const dart = process.env.METROMIND_DART || sdk || 'dart';
const work = mkdtempSync(join(tmpdir(),'metromind-dart-'));
const out = join(work,'bridge.js');
let code;
try {
  execFileSync(dart,['compile','js','--packages='+packages,'--csp','--no-source-maps','-O2','-o',out,join(here,'bridge.dart')],{cwd:root,stdio:'inherit',windowsHide:true});
  code=readFileSync(out,'utf8').replace(/<\/script/gi,'<\\/script');
} finally {
  // Only these compiler outputs in this invocation's private scratch folder.
  for(const path of [out,out+'.deps',out+'.map']) if(existsSync(path)) unlinkSync(path);
  rmdirSync(work);
}
const target=join(here,'../components');
mkdirSync(target,{recursive:true});
const dest=join(target,'metro-engine.html');
writeFileSync(dest,[
  '<!-- title: 离线路网与路线引擎 -->',
  '<!-- desc: 由 design/preview/build.mjs 从原 App 本地资产和纯 Dart 包生成。 -->',
  '<script type="application/octet-stream" id="metro-offline">'+data+'</script>',
  '<script id="metro-engine">\n'+code+'\n</script>\n',
].join('\n'));
console.log('Bundled',map.length,'lines,',network.asOf,'in',dest);

