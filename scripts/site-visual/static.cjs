// Instrument the standalone web pages as well as the Metro export. The
// inventory retains zero counters even for scripts that never get requested.
const fs=require('node:fs');
const {createInstrumenter}=require('../../frontends/portal/node_modules/istanbul-lib-instrument');
fs.mkdirSync('evidence/inventory',{recursive:true});
// The website review builds a disposable copy before Metro runs. Supply
// one repeatable draw only to the account picture sampler. Keep the actual
// ownership filter, selected picture, swap and nine-picture cap in use.
const picker='frontends/portal/src/ui/AvatarPicker.tsx';
const source=fs.readFileSync(picker,'utf8');
const draw='Math.random() * candidates.length';
if(source.split(draw).length!==2)throw Error('Account picture sampler changed');
fs.writeFileSync(picker,source.replace(draw,'0.5 * candidates.length'.padEnd(draw.length)));

// Only the boards component test provides this binding. Hold the first
// scene after worker execution, outside its startup and execution budgets.
// Keep the source line numbers used by the coverage links.
const preparation='frontends/portal/src/game/preparePresentationResponse.ts';
const webSource=fs.readFileSync(preparation,'utf8');
const decode='const result = decodeResult(text);';
if(webSource.split(decode).length!==2)throw Error('Board preparation changed');
fs.writeFileSync(preparation,webSource.replace(decode,
  'if(globalThis.__bpHoldFirstScene)await globalThis.__bpHoldFirstScene(); '+decode));

// The build serializes the HTTP classifier into worker.js. That worker has
// no access to the page's Istanbul counters. Give the generator the original
// module while keeping the shared script instrumented for all page clients.
const generator='tools/portal-web-assets.mjs';
const generatorSource=fs.readFileSync(generator,'utf8');
const outbox='static/shared/bug-report-outbox.js';
const workerImport=`'../${outbox}'`;
if(generatorSource.split(workerImport).length!==2)throw Error('Worker reporting import changed');
fs.copyFileSync(outbox,'tools/visual-worker-outbox.cjs');
fs.writeFileSync(generator,generatorSource.replace(workerImport,"'./visual-worker-outbox.cjs'"));

for(const file of ['tools/portal-startup.js','static/declarative-ui.js','static/i18n.js',
  'static/site-bug-report.js','static/tutorial-frame.js','static/shared/activity-timestamp.js',
  outbox,'static/shared/call-engine.js','static/shared/native-call.js','static/shared/device-storage.js']){
  const instrument=createInstrumenter({compact:true,coverageGlobalScope:'globalThis',coverageGlobalScopeFunc:false});
  const source=fs.readFileSync(file,'utf8');
  let code=instrument.instrumentSync(source,file);
  if(file==='static/tutorial-frame.js'){
    // bootstrap.toString() runs in a separate sandbox which does not have
    // access to the parent document's Istanbul counter function. Serialize
    // the original function and leave its isolated counters at zero.
    const bootstrap=source.slice(source.indexOf('function bootstrap('),source.indexOf('function documentSource('));
    if(!code.includes('bootstrap.toString()'))throw Error('Tutorial bootstrap changed');
    code=code.replace('bootstrap.toString()',()=>JSON.stringify(bootstrap));
  }
  fs.writeFileSync(file,code);
  fs.writeFileSync('evidence/inventory/'+file.replaceAll('/','_')+'.coverage.json',JSON.stringify(instrument.lastFileCoverage()));
}
