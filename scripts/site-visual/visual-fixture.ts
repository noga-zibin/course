import {test as base, type Page} from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
export * from '@playwright/test';
const directory=path.resolve(__dirname,'../../../evidence');
const totals:any={};
const seen=new Set<string>();
let current:Page|undefined;
let number=0;

function accumulate(report:any){
  for(const [file,entry] of Object.entries<any>(report)){
    if(!totals[file]){totals[file]=entry;continue;}
    const target=totals[file];
    for(const kind of ['s','f','b']){
      for(const [key,count] of Object.entries<any>(entry[kind])){
        if(kind==='b')count.forEach((v:number,i:number)=>{target.b[key][i]=Math.max(target.b[key][i],v);});
        else target[kind][key]=Math.max(target[kind][key],count);
      }
    }
  }
}
export const test=base.extend<{evidence:void}>({
  evidence:[async({page},use,info)=>{
    current=page;seen.clear();number=0;
    fs.mkdirSync(directory,{recursive:true});
    await page.context().exposeFunction('__bpCoverage',accumulate);
    await page.context().addInitScript(()=>{
      const w=window as any;
      // Statement maps are already saved by the build job.
      w.__bpCounts=()=>Object.fromEntries(Object.entries<any>(w.__coverage__||{}).map(
        ([file,{s,f,b}])=>[file,{s,f,b}]));
      addEventListener('pagehide',()=>{if(w.__coverage__)void w.__bpCoverage(w.__bpCounts());});
    });
    try{await use();}
    finally{
      await visualCheckpoint(0);
      for(const tab of page.context().pages()){
        if(!local(tab))continue;
        const data=await tab.evaluate(()=>(window as any).__bpCounts?.()).catch(()=>null);
        if(data)accumulate(data);
        await tab.unrouteAll({behavior:'wait'});
      }
      fs.writeFileSync(path.join(directory,'coverage-'+info.workerIndex+'.json'),JSON.stringify(totals));
      current=undefined;
    }
  },{auto:true}],
});

function local(tab:Page){
  return !tab.isClosed()&&/^http:\/\/(localhost|127\.0\.0\.1):/.test(tab.url());
}

export async function visualCheckpoint(line:number){
  if(!current)return;
  for(const tab of current.context().pages()){
    if(local(tab))await capture(tab,line);
  }
}

async function capture(page:Page,line:number){
  const info=test.info();
  // Interrupting atomic storage fault scenarios can itself change which
  // offline writes get acknowledged. Still collect their final frame.
  if(line&&info.file.endsWith('storage-quota.spec.ts'))return;
  // React Native Web fades dialogs over their previous screen. Measure
  // after the finite transition, without advancing board animations or clocks.
  await page.evaluate(async()=>{
    const dialogs=Array.from(document.querySelectorAll('[role="dialog"],[aria-modal="true"]'));
    if(!dialogs.length)return;
    const pending=document.getAnimations().filter(animation=>{
      const effect=animation.effect;
      if(!(effect instanceof KeyframeEffect)||!effect.target||effect.getTiming().iterations===Infinity)return false;
      const target=effect.target;
      return dialogs.some(dialog=>target.contains(dialog)||dialog.contains(target));
    });
    if(pending.length)await Promise.race([Promise.allSettled(pending.map(a=>a.finished)),
      new Promise(resolve=>setTimeout(resolve,380))]);
  }).catch(()=>{});
  const shot=await page.evaluate(()=>{
    const sites=new Set<string>(),visited=new Set<any>(),elements:string[]=[];
    const overflow:string[]=[];
    const controls=new Set<string>();
    const visible=(el:Element)=>{
      const rect=el.getBoundingClientRect();
      const l=Math.max(0,rect.x),r=Math.min(innerWidth,rect.right),t=Math.max(0,rect.y),b=Math.min(innerHeight,rect.bottom);
      if(r<=l||b<=t||!el.checkVisibility({opacityProperty:true,visibilityProperty:true}))return false;
      const at=document.elementFromPoint((l+r)/2,(t+b)/2);
      return at&&(el.contains(at)||at.contains(el));
    };
    for(const el of document.querySelectorAll('body *')){
      if(!visible(el))continue;
      const key=Object.keys(el).find(k=>k.startsWith('__reactFiber$'));
      let fiber=key&&(el as any)[key];
      while(fiber&&!visited.has(fiber)){
        visited.add(fiber);
        const id=fiber.memoizedProps?.['data-bp-site'];
        if(id)sites.add(id);
        fiber=fiber.return;
      }
      const role=el.getAttribute('role')||el.tagName.toLowerCase();
      if(['div','span','path','svg','g','br'].includes(role))continue;
      const rect=el.getBoundingClientRect();
      // Keep control identities distinct from state-dependent captions, user data and typed values.
      const id=el.closest('[data-testid]')?.getAttribute('data-testid');
      const name=el.getAttribute('aria-label')||el.getAttribute('placeholder')||'';
      controls.add([role,id||'',name].join(' | '));
      if(rect.left<-1||rect.right>innerWidth+1)overflow.push(role+' '+Math.round(rect.left)+'..'+Math.round(rect.right));
      elements.push([role,el instanceof HTMLInputElement||el instanceof HTMLTextAreaElement?el.value:'',
        Math.round(rect.left),Math.round(rect.top),el.getAttribute('aria-checked'),el.getAttribute('aria-expanded'),
        el.getAttribute('aria-selected'),el.getAttribute('aria-disabled'),el===document.activeElement].join('/'));
    }
    return {sites:[...sites].sort(),elements,overflow,labels:[...controls],text:document.body.innerText,width:innerWidth,height:innerHeight,y:scrollY};
  }).catch(()=>null);
  if(!shot||(!shot.text&&!shot.elements.length))return;
  const signature=createHash('sha256').update(JSON.stringify(shot)).digest('hex');
  if(seen.has(signature))return;

  const spec=path.basename(info.file,'.spec.ts');
  const key=[info.project.name,spec,info.testId.slice(-10),info.retry].join('-');
  const stem=key+'-'+String(++number).padStart(3,'0');
  const out=path.join(directory,'shots',spec);
  fs.mkdirSync(out,{recursive:true});
  const image=await page.screenshot({type:'jpeg',quality:85,scale:'css',timeout:6000,caret:'hide'}).catch(()=>null);
  if(!image){
    if(!page.isClosed())console.warn('Capture interrupted',spec,line);
    return;
  }
  seen.add(signature);
  fs.writeFileSync(path.join(out,stem+'.jpg'),image);
  fs.writeFileSync(path.join(out,stem+'.json'),JSON.stringify({title:info.title,project:info.project.name,line,
    sites:shot.sites,width:shot.width,height:shot.height,controls:shot.elements.length,labels:shot.labels,overflow:shot.overflow}));
}
