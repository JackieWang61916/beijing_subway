// Bundle the same inputs used by Flutter. ScreenBench previews have no network access.
import {execFileSync} from 'node:child_process';
import {readFileSync, writeFileSync, mkdirSync, mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {gzipSync} from 'node:zlib';
const here = fileURLToPath(new URL('.',import.meta.url));
const root = resolve(here,'../..');
const source = name => JSON.parse(readFileSync(join(root,'apps/mobile/assets',name+'.json'),'utf8'));
const network=source('beijing_route_candidate'), timetable=source('network_timetable');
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
const out = join(mkdtempSync(join(tmpdir(),'metromind-dart-')),'bridge.js');
const dart = process.env.METROMIND_DART || 'dart';
execFileSync(dart,['compile','js','--csp','--no-source-maps','-O2','-o',out,join(here,'bridge.dart')],{cwd:root,stdio:'inherit'});
const code=readFileSync(out,'utf8').replace(/<\/script/gi,'<\\/script');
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

