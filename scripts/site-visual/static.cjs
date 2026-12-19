// Instrument the standalone web pages as well as the Metro export. The
// inventory retains zero counters even for scripts that never get requested.
const fs=require('node:fs');
const {createInstrumenter}=require('../../frontends/portal/node_modules/istanbul-lib-instrument');
fs.mkdirSync('evidence/inventory',{recursive:true});
for(const file of ['tools/portal-startup.js','static/declarative-ui.js','static/i18n.js',
  'static/site-bug-report.js','static/tutorial-frame.js','static/shared/activity-timestamp.js',
  'static/shared/bug-report-outbox.js','static/shared/call-engine.js','static/shared/device-storage.js']){
  const instrument=createInstrumenter({compact:true,coverageGlobalScope:'globalThis',coverageGlobalScopeFunc:false});
  const code=instrument.instrumentSync(fs.readFileSync(file,'utf8'),file);
  fs.writeFileSync(file,code);
  fs.writeFileSync('evidence/inventory/'+file.replaceAll('/','_')+'.coverage.json',JSON.stringify(instrument.lastFileCoverage()));
}
