const {webkit}=require('@playwright/test');
const fs=require('node:fs');
const keys=Object.values(require('./cases.json')).flatMap(x=>Object.keys(x));
(async()=>{
  const browser=await webkit.launch();
  try{
    for(const [size,width,height] of [['phone',393,852],['tablet',820,1180],['laptop',1376,1032]]){
      if(process.env.SIZE!==size)continue;
      const context=await browser.newContext({viewport:{width,height},deviceScaleFactor:size==='phone'?3:2,
        isMobile:size!=='laptop',reducedMotion:'reduce',hasTouch:size!=='laptop'});
      // Show the real web contact import control without loading a remote SDK.
      // The contact chooser scenarios supply in-memory names directly.
      await context.addInitScript(()=>{window.google={accounts:{oauth2:{}}};});
      const page=await context.newPage();
      page.on('pageerror',error=>console.warn(error.message));
      await page.goto('http://127.0.0.1:8734/static/app/');
      await page.waitForFunction(()=>typeof globalThis.pairedShow==='function');
      await page.addStyleTag({content:`
        [role="progressbar"], [role="progressbar"] *, [data-testid="loading-spinner"] * {
          animation-play-state: paused !important;
        }
      `});
      fs.mkdirSync('shots',{recursive:true});
      const errors=[];
      for(const [index,key] of keys.entries()){
        if(key.startsWith('reader-')){
          const reader=await context.newPage();
          await reader.route('**/*',route=>route.abort());
          await reader.setContent(require('../../bundle/reader.json')[key.slice(7)]);
          await reader.screenshot({path:'shots/'+String(index).padStart(3,'0')+'.png'});
          await reader.close();
          continue;
        }
        const result=await page.evaluate(i=>globalThis.pairedShow(i),index);
        console.log(index,key,result.failure||'OK');
        if(result.key!==key||result.failure)errors.push(result);
        if(key==='platform-chat-games'){
          await page.getByText('Game suggestions unavailable',{exact:true}).waitFor({state:'visible'});
        }
        await page.screenshot({animations:'disabled',caret:'hide',path:'shots/'+String(index).padStart(3,'0')+'.png',timeout:9000});
      }
      fs.writeFileSync('shots/errors.json',JSON.stringify(errors));
      if(errors.length)process.exitCode=1;
    }
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
