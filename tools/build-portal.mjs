#!/usr/bin/env node
import {createHash} from 'node:crypto';
import {spawnSync} from 'node:child_process';
import {readFileSync,writeFileSync,readdirSync,mkdirSync,realpathSync,renameSync,rmSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {preparePortalWebAssets,renderPortalServiceWorker} from './portal-web-assets.mjs';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
await import('./build-site-bug-capture.mjs');
const app=path.join(root,'frontends/portal'),destination=path.join(root,'static/app');
const out=path.join(app,'.expo',`web-build-${process.pid}`);
const mapDirectory=process.env.BUILDPLAY_PORTAL_SOURCE_MAPS;
const walk=(directory)=>readdirSync(directory,{withFileTypes:true}).flatMap(item=>item.isDirectory()?walk(path.join(directory,item.name)):[path.join(directory,item.name)]);
const mapOptions=mapDirectory?['--source-maps','external']:[];
const build=spawnSync(process.execPath,[path.join(app,'node_modules/expo/bin/cli'),'export','--platform','web',...mapOptions,'--output-dir',out],{cwd:app,stdio:'inherit',env:{...process.env,CI:'1'}});
if(build.status!==0)process.exit(build.status||1);
for(const file of walk(out).filter(file=>file.endsWith('.js'))){
  const source=readFileSync(file,'utf8');
  const publicSource=source.replace(/^[\t ]*\/\/[#@][\t ]*sourceMappingURL=[^\r\n]*|\/\*[#@][\t ]*sourceMappingURL=[^\r\n]*?\*\/(?=[\t ]*\r?$)/gm,'');
  if(source!==publicSource)writeFileSync(file,publicSource);
}
const readMap=file=>JSON.parse(readFileSync(file+'.map','utf8'));
let html=readFileSync(path.join(out,'index.html'),'utf8');
// A missing runtime must not let a dependent script execute and report
// secondary exceptions before startup recovery can replace the stale shell.
// Combine only the ordered, deferred entry scripts. Metro's dynamic imports
// still resolve their own hashed files when the destination is opened.
const entryTags=[...html.matchAll(/<script src="(\/static\/app\/_expo\/static\/js\/web\/[\w.-]+\.js)" defer><\/script>/g)];
if (entryTags.length>1) {
  const files=entryTags.map(([,url])=>path.join(out,url.slice('/static/app/'.length)));
  const parts=files.map(file=>readFileSync(file,'utf8'));
  const source=parts.join('\n;\n');
  const hash=createHash('sha256').update(source).digest('hex').slice(0,32);
  const name='index-'+hash+'.js';
  const combined=path.join(path.dirname(files[0]),name);
  writeFileSync(combined,source);
  if(mapDirectory){
    let line=0;
    const sections=files.map((file,index)=>{
      const section={offset:{line,column:0},map:readMap(file)};
      line+=parts[index].split(/\r\n|[\n\r\u2028\u2029]/).length+1;
      return section;
    });
    writeFileSync(combined+'.map',JSON.stringify({version:3,file:name,sections}));
  }
  const url=path.posix.join(path.posix.dirname(entryTags[0][1]),name);
  html=html.replace(entryTags[0][0],'<script src="'+url+'" defer></script>');
  for(const [tag] of entryTags.slice(1))html=html.replace(tag,'');
  for(const file of files)rmSync(file);
}
const startup=['static/shared/google-identity.js','tools/portal-startup.js']
  .map(file=>readFileSync(path.join(root,file),'utf8')).join('\n');
html=html.replace(/<script(?=\s[^>]*\bsrc="\/static\/app\/_expo\/static\/js\/web\/)/g,
  '<script data-portal-entry');
if(!html.includes('<head>')||!html.includes('<script data-portal-entry ')){
  throw new Error('Web export must include a head and a marked startup script');
}
html=html.replace('<head>','<head><script>'+startup+'</script>');
html=html.replace('</head>','<meta name="theme-color" content="#10141f"><meta name="apple-mobile-web-app-capable" content="yes"><link rel="manifest" href="/static/app/manifest.webmanifest"><link rel="apple-touch-icon" href="/static/portal-icon-180.png"><style>html,body,body *{scrollbar-color:#526577 #10141f}[data-testid="portal-dialog-scroll"]{min-height:0;scrollbar-gutter:stable}</style></head>');
writeFileSync(path.join(out,'index.html'),html);
const scripts=[...html.matchAll(/<script[^>]+src="([^"]+)"/g)].map(match=>match[1]);
const styles=[...html.matchAll(/<link[^>]+href="([^"]+\.css[^\"]*)"/g)].map(match=>match[1]);
if(scripts.length!==1||scripts.some(url=>!url.startsWith('/static/app/')))throw new Error('Web export must use /static/app for all entry scripts');
// The service worker precaches both files, but only login belongs in HTML.
const chunks=walk(out).map(file=>'/static/app/'+path.relative(out,file).split(path.sep).join('/')).filter(url=>url.startsWith('/static/app/_expo/static/js/web/') && url.endsWith('.js') && !scripts.includes(url));
if (chunks.length!==1 || !chunks[0].includes('/portalSite-')) {
  throw new Error('Expected one deferred Portal site bundle, got '+chunks.join(', '));
}
writeFileSync(path.join(out,'entry.json'),JSON.stringify({scripts,styles,chunks}));
// An opaque srcdoc frame has no HTTP location for Metro to resolve a
// dynamic import against. Classic scripts use the enclosing document base.
writeFileSync(path.join(out,'compat.js'),`window.buildPlayPreviewScripts=(async()=>{
  try {
    const entry=${JSON.stringify({scripts:[...scripts,...chunks],styles})};
    for(const href of entry.styles){
      const link=document.createElement('link');
      link.rel='stylesheet';link.href=href;document.head.appendChild(link);
    }
    for(const src of entry.scripts)await new Promise((resolve,reject)=>{
      const script=document.createElement('script');
      script.src=src;script.onload=resolve;script.onerror=reject;document.body.appendChild(script);
    });
  }catch(error){
    document.getElementById('root').textContent='The shared game renderer could not load. Refresh while connected.';
  }
})();`);
writeFileSync(path.join(out,'manifest.webmanifest'),JSON.stringify({id:'/static/portal.html',name:'BuildPlay',short_name:'BuildPlay',start_url:'/portal',scope:'/',share_target:{action:'/portal/share',method:'POST',enctype:'multipart/form-data',params:{title:'title',text:'text',url:'url',files:[{name:'files',accept:['image/*','video/*','audio/*','application/pdf','text/plain']}]}},display:'standalone',background_color:'#10141f',theme_color:'#10141f',icons:[{src:'/static/portal-icon-192.png',sizes:'192x192',type:'image/png'},{src:'/static/portal-icon-512.png',sizes:'512x512',type:'image/png'}]}));
const gitRevision=spawnSync('git',['rev-parse','HEAD'],{cwd:root,encoding:'utf8'});
const commit=process.env.GITHUB_SHA||gitRevision.stdout.trim();
writeFileSync(path.join(out,'version.json'),JSON.stringify({version:'2.0.0',commit}));
if(mapDirectory){
  const requested=path.resolve(mapDirectory);
  const privatePath=path.join(realpathSync(path.dirname(requested)),path.basename(requested));
  const relative=path.relative(realpathSync(root),privatePath);
  if(!relative.startsWith('..'+path.sep))throw new Error('Write Portal source maps outside the checkout');
  mkdirSync(privatePath,{mode:0o700});
  const files=[...scripts,...chunks].map(url=>{
    const file=path.join(out,url.slice('/static/app/'.length));
    const name=path.basename(file)+'.map';
    const map=readMap(file);
    writeFileSync(path.join(privatePath,name),JSON.stringify(map),{mode:0o600,flag:'wx'});
    return {url,name,sha256:createHash('sha256').update(readFileSync(file)).digest('hex')};
  });
  writeFileSync(path.join(privatePath,'manifest.json'),JSON.stringify({commit,files}),{mode:0o600,flag:'wx'});
}
const {cache,assets,versionedAssets}=preparePortalWebAssets({output:out,staticDirectory:path.join(root,'static')});
writeFileSync(path.join(out,'worker.js'),renderPortalServiceWorker({cache,assets,versionedAssets}));
console.log(`Shared portal exported: ${assets.length+versionedAssets.length} files, cache ${cache}`);
// Publish entry files only after every hashed asset exists. Existing pages and
// tests can finish loading an earlier bundle while a local rebuild is running.
mkdirSync(destination,{recursive:true});
const entries=new Set(['index.html','entry.json','compat.js','manifest.webmanifest','worker.js','version.json']);
const outputFiles=walk(out).filter(file=>!file.toLowerCase().endsWith('.map'));
for(const file of outputFiles){
  if(/\.(js|html)$/.test(file)&&/googletagmanager\.com|google-analytics\.com|app-measurement\.com/i.test(readFileSync(file,'utf8'))){
    throw new Error('Unexpected tracking endpoint in '+path.relative(out,file));
  }
}
for(const file of outputFiles.filter(file=>!entries.has(path.relative(out,file)))){
  const target=path.join(destination,path.relative(out,file));mkdirSync(path.dirname(target),{recursive:true});writeFileSync(target,readFileSync(file));
}
for(const name of ['entry.json','compat.js','manifest.webmanifest','version.json','worker.js','index.html']){
  const temporary=path.join(destination,`.${name}.${process.pid}`);writeFileSync(temporary,readFileSync(path.join(out,name)));renameSync(temporary,path.join(destination,name));
}
rmSync(out,{recursive:true,force:true});
