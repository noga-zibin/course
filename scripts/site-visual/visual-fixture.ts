import {expect, test as base, type Browser, type BrowserContext, type Page, type Request} from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
export * from '@playwright/test';
const directory=path.resolve(__dirname,'../../../evidence');
const totals:any={};
const linked=new Map<string,Set<string>>();
const puzzleReads=new WeakMap<Page,Set<Request>>();
// Two accounts can show the same modal over different drafts. Keep each tab’s evidence.
let captured=new WeakMap<Page,Set<string>>();
let current:{browser:Browser; primary:BrowserContext; existing:Set<BrowserContext>}|undefined;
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
  // Keep the page, its API requests and any no-JS contexts on one origin.
  // Public game imports must not modify the read-only homepage directory.
  baseURL:async({baseURL},use,info)=>{
    const port=info.tags.includes('@public-home')?8130:info.tags.includes('@public-game')?8131:null;
    await use(port?`http://127.0.0.1:${port}`:baseURL);
  },
  evidence:[async({page,browser},use,info)=>{
    const primary=page.context();
    const pending=new Set<Request>();
    puzzleReads.set(page,pending);
    page.on('request',request=>{
      if(new URL(request.url()).pathname==='/daily-puzzles/today')pending.add(request);
    });
    page.on('requestfinished',request=>pending.delete(request));
    page.on('requestfailed',request=>pending.delete(request));
    // Admission happens before API request logging. Record only the
    // resource class and test location, never URLs or account headers.
    primary.on('response',response=>{
      if(response.status()===429&&response.headers()['x-buildplay-busy']==='1'){
        const pathname=new URL(response.url()).pathname;
        const kind=pathname.startsWith('/static/avatars/')?'avatar':
          pathname.startsWith('/static/')?'static':pathname.endsWith('/cover')?'cover':'other';
        console.warn('Website request admission rejected',info.project.name,
          path.basename(info.file),info.line,response.request().resourceType(),kind);
      }
    });
    current={browser,primary,existing:new Set(browser.contexts())};
    captured=new WeakMap();number=0;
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

export async function visualCheckpoint(line:number,screenshotPage?:Page){
  if(!current)return;
  const {browser,primary,existing}=current;
  for(const context of browser.contexts()){
    if(context!==primary&&existing.has(context))continue;
    for(const tab of context.pages()){
      if(!local(tab))continue;
      if(context!==primary){
        // A guest tab can close at any checkpoint. Keep the complete snapshot
        // but send one JSON string instead of passing tens of thousands of
        // individual counters through Playwright's object serializer each time.
        const counts=await tab.evaluate(()=>JSON.stringify(Object.fromEntries(
          Object.entries<any>((window as any).__coverage__||{}).map(([file,{s,f,b}])=>[file,{s,f,b}])
        ))).catch(()=>null);
        if(counts)accumulate(JSON.parse(counts));
      }
      // Keep collecting other tabs for coverage, but only the page the
      // journey chose is an explicit screenshot checkpoint.
      await capture(tab,line,tab===screenshotPage);
    }
  }
}

async function capture(page:Page,line:number,explicit:boolean){
  const info=test.info();
  // Interrupting atomic storage fault scenarios can itself change which
  // offline writes get acknowledged. Still collect their final frame.
  if(line&&info.file.endsWith('storage-quota.spec.ts'))return;
  // React Native Web fades dialogs over their previous screen. Measure
  // after the finite transition, without advancing board animations or clocks.
  // Allow the interaction to commit a newly mounted dialog before looking
  // for animations. Browser time may be frozen by the test.
  if(line)await page.waitForTimeout(info.file.endsWith('notifications.spec.ts')?160:40).catch(()=>{});
  // Discovery can insert a card above the action under test. Let the lookup
  // finish before measuring, including when it returns no eligible puzzle.
  const pending=puzzleReads.get(page);
  if(pending?.size)await expect.poll(()=>pending.size,{timeout:15000}).toBe(0);
  // A blank background can have the same control signature as the loaded
  // board. Require the actual preview pixels before recording that signature.
  const ready=()=>page.evaluate(()=>Array.from(document.querySelectorAll('[data-testid="daily-puzzle-card"]'))
    .every(card=>{
      const {top,bottom}=card.getBoundingClientRect();
      if(top>=innerHeight||bottom<=0)return true;
      const image=card.querySelector('img');
      return image?.complete&&image.naturalWidth===1200&&image.naturalHeight===630;
    }));
  await expect.poll(()=>ready().catch(()=>page.isClosed()),
    {timeout:20000,message:'Daily puzzle board preview did not load'}).toBe(true);
  const loginFading=await page.evaluate(async()=>{
    const dialogs=Array.from(document.querySelectorAll('[role="dialog"],[aria-modal="true"],[data-testid="match-reactions"]'));
    if(!dialogs.length)return;
    const pending=document.getAnimations().filter(animation=>{
      const effect=animation.effect;
      if(!(effect instanceof KeyframeEffect)||!effect.target||effect.getTiming().iterations===Infinity)return false;
      const target=effect.target;
      return dialogs.some(dialog=>target.contains(dialog)||dialog.contains(target));
    });
    if(pending.length)await Promise.race([Promise.allSettled(pending.map(a=>a.finished)),
      new Promise(resolve=>setTimeout(resolve,380))]);
    // Animated.timing updates inline opacity in JS, outside getAnimations().
    return Array.from(document.querySelectorAll('[data-testid="login-method-panel"]'))
      .some(panel=>getComputedStyle(panel).opacity!=='1');
  }).catch(()=>{});
  if(loginFading)await page.waitForFunction(()=>
    Array.from(document.querySelectorAll('[data-testid="login-method-panel"]'))
      .every(panel=>getComputedStyle(panel).opacity==='1'),undefined,{timeout:3000});
  const shot=await page.evaluate(sequence=>{
    const sites=new Set<string>(),visited=new Set<any>(),elements:string[]=[];
    const overflow:string[]=[];
    const controls=new Set<string>();
    const graphics:string[]=[];
    // React can leave a DOM node pointing to the previous render. Index
    // host elements from the committed tree, including modal portals.
    const currentHosts=new Map<Element,any>();
    const roots=new Set();
    const host=(el:Element)=>{
      if(currentHosts.has(el))return currentHosts.get(el);
      const key=Object.keys(el).find(k=>k.startsWith('__reactFiber$'));
      if(!key)return;
      let root=(el as any)[key];
      while(root?.return)root=root.return;
      const current=root?.stateNode?.current;
      if(current&&!roots.has(current)){
        roots.add(current);
        const pending=[current];
        while(pending.length){
          const fiber=pending.pop();
          if(fiber.stateNode instanceof Element)currentHosts.set(fiber.stateNode,fiber);
          if(fiber.child)pending.push(fiber.child);
          if(fiber.sibling)pending.push(fiber.sibling);
        }
      }
      return currentHosts.get(el);
    };
    const dialogBounds=new Map<Element,DOMRect>();
    for(const scroll of document.querySelectorAll('[data-testid="portal-dialog-scroll"]')){
      dialogBounds.set(scroll,scroll.getBoundingClientRect());
    }
    const visible=(el:Element,decoration=false)=>{
      const rect=el.getBoundingClientRect();
      // A hit on the dialog itself can otherwise count controls scrolled behind
      // its header. Probe the visible part of rows that straddle the scroll edge.
      const scroll=dialogBounds.size&&el.closest('[data-testid="portal-dialog-scroll"]');
      const clip=scroll?dialogBounds.get(scroll):undefined;
      const l=Math.max(0,rect.x,clip?.left??0),r=Math.min(innerWidth,rect.right,clip?.right??innerWidth);
      const t=Math.max(0,rect.y,clip?.top??0),b=Math.min(innerHeight,rect.bottom,clip?.bottom??innerHeight);
      if(r<l||b<t||!el.checkVisibility({opacityProperty:true,visibilityProperty:true}))return false;
      const hit=(x:number,y:number)=>{
        const at=document.elementFromPoint(x,y);
        return at&&(el.contains(at)||(!decoration&&at.contains(el)));
      };
      if(r>l&&b>t&&hit((l+r)/2,(t+b)/2))return true;
      // The avatar or name can obscure the center of a visible backdrop.
      // Require a real hit elsewhere on the clipped surface. A hidden or
      // fully covered decoration still has no point the browser can hit.
      if(decoration&&r>l&&b>t){
        for(const x of [.1,.5,.9])for(const y of [.1,.5,.9]){
          if(hit(l+x*(r-l),t+y*(b-t)))return true;
        }
      }
      // A visible outline often has an empty center. Horizontal strokes
      // can even have a zero-height bounding box. Sample the actual path.
      if(!(el instanceof SVGGeometryElement)||el.closest('defs,clipPath,mask'))return false;
      const transform=el.getScreenCTM();
      if(!transform)return false;
      try{
        const length=el.getTotalLength();
        for(const fraction of [.125,.375,.625,.875]){
          const point=el.getPointAtLength(length*fraction).matrixTransform(transform);
          if(document.elementFromPoint(point.x,point.y)===el)return true;
        }
      }catch{ /* Empty path. */ }
      return false;
    };
    const observe=(el:Element)=>{
      let fiber=host(el);
      while(fiber&&!visited.has(fiber)){
        visited.add(fiber);
        const id=fiber.memoizedProps?.['data-bp-site'];
        if(id)sites.add(id);
        fiber=fiber.return;
      }
    };
    for(const el of document.querySelectorAll('body *')){
      if(!visible(el))continue;
      if(el instanceof SVGGeometryElement)graphics.push(el.outerHTML);
      if(el instanceof HTMLVideoElement){
        const camera=el.srcObject instanceof MediaStream?el.srcObject.getVideoTracks()[0]:undefined;
        graphics.push([el.videoWidth,el.videoHeight,el.readyState,el.paused,camera?.enabled].join('/'));
      }
      observe(el);
      // A new photo or an independently scrolled panel can otherwise look
      // identical in a DOM signature despite displaying different pixels.
      if(el.scrollLeft||el.scrollTop)graphics.push([el.scrollLeft,el.scrollTop].join(','));
      if(el instanceof HTMLElement && el.style.backgroundImage)graphics.push(el.style.backgroundImage);
      const role=el.getAttribute('role')||el.tagName.toLowerCase();
      if(['div','span','path','svg','g','br'].includes(role))continue;
      const rect=el.getBoundingClientRect();
      // Keep control identities distinct from state-dependent captions, user data and typed values.
      const id=el.closest('[data-testid]')?.getAttribute('data-testid');
      const name=el.getAttribute('aria-label')||el.getAttribute('placeholder')||'';
      controls.add([role,id||'',name].join(' | '));
      if(rect.left<-1||rect.right>innerWidth+1)overflow.push(role+' '+Math.round(rect.left)+'..'+Math.round(rect.right));
      elements.push([role,el instanceof HTMLInputElement||el instanceof HTMLTextAreaElement?el.value:'',
        // Native switch inputs can change without changing aria-checked or their value.
        el instanceof HTMLInputElement ? el.checked : null,
        Math.round(rect.left),Math.round(rect.top),el.getAttribute('aria-checked'),el.getAttribute('aria-expanded'),
        el.getAttribute('aria-selected'),el.getAttribute('aria-pressed'),el.getAttribute('aria-disabled'),
        el===document.activeElement].join('/'));
    }
    // Frame art, tutorial guides and token rewards ignore taps. Probe each after
    // recording the controls below it, then restore it before the next probe.
    // Test the painted SVG strokes individually, since the ring center is empty.
    const decorations=Array.from(document.querySelectorAll<HTMLElement|SVGGeometryElement>(
      '[data-testid^="cosmetic-frame-art-"],[data-testid="store-preview-halo"],'+
      '[data-testid="profile-backdrop-image"],[data-testid="profile-backdrop-image"] + div,'+
      '[data-testid="tutorial-guide"] :is(circle,line,polygon,path),'+
      '[data-testid="token-confetti"] > *'));
    // Only probe the coin, star and amount inside the badge. The transparent
    // full-screen reward layer also spans the viewport while the badge fades.
    for(const amount of document.querySelectorAll<HTMLElement>('[data-testid="token-reward"]')){
      const badge=amount.parentElement;
      if(badge)decorations.push(...badge.querySelectorAll<HTMLElement>('*'));
    }
    for(const el of decorations){
      const image=el.querySelector('img');
      if(image&&(!image.complete||!image.naturalWidth))continue;
      const prev=el.getAttribute('style');
      const shape=el instanceof SVGGeometryElement?el.outerHTML:null;
      try{
        if(getComputedStyle(el).pointerEvents==='none'){
          el.style.setProperty('pointer-events',shape?'visiblePainted':'auto','important');
        }
        if(visible(el,true)){
          observe(el);
          if(shape)graphics.push(shape);
        }
      }finally{
        if(prev===null)el.removeAttribute('style');
        else el.setAttribute('style',prev);
      }
    }
    // Playwright's installed clock can give successive reloads the same
    // timeOrigin. Keep the first capture number on the actual document.
    const documentId=(document as any).__bpDocumentId??=sequence;
    return {sites:[...sites].sort(),elements,graphics,overflow,labels:[...controls],text:document.body.innerText,width:innerWidth,height:innerHeight,y:scrollY,
      documentId};
  },number).catch(()=>null);
  if(!shot||(!shot.text&&!shot.elements.length))return;
  const {documentId,...layout}=shot;
  const signatureHash=createHash('sha256').update(JSON.stringify(layout));
  if(info.file.endsWith('compat.spec.ts')){
    for(const frame of page.frames().filter(frame=>frame.url()==='about:srcdoc')){
      const state=await frame.evaluate(()=>[document.body?.innerText,...Array.from(document.querySelectorAll('input'),el=>el.value)]).catch(()=>[]);
      signatureHash.update(JSON.stringify(state));
    }
  }
  // Separate explicit screenshots can intentionally prove that different
  // inputs paint the same result, even across a document reload.
  const baseSignature=signatureHash.digest('hex');
  const signature=explicit?`${baseSignature}:screenshot:${documentId}:${line}`:baseSignature;
  const seen=captured.get(page)??new Set<string>();
  if(seen.has(signature))return;

  const spec=path.basename(info.file,'.spec.ts');
  const key=[info.project.name,spec,info.testId.slice(-10),info.retry].join('-');
  const stem=key+'-'+String(++number).padStart(3,'0');
  const out=path.join(directory,'shots',spec);
  fs.mkdirSync(out,{recursive:true});
  // Snapshot counters immediately before capture. Preserve the first image
  // for each hit per worker, separate from the visible React sites. This
  // does not imply a handler had any observable effect on the page.
  const executed=await page.evaluate(()=>{
    const w=window as any;
    const sent=w.__bpSentHits??=new Map<string,Set<string>>();
    const delta:Record<string,string[]>={};
    for(const [file,entry] of Object.entries<any>(w.__coverage__||{})){
      let done=sent.get(file);
      if(!done){done=new Set();sent.set(file,done);}
      const add=(id:string)=>{
        if(!done.has(id)){done.add(id);(delta[file]??=[]).push(id);}
      };
      for(const kind of ['s','f']){
        for(const key in entry[kind])if(entry[kind][key])add(kind+key);
      }
      for(const key in entry.b){
        const branches=entry.b[key];
        for(let i=0;i<branches.length;i++)if(branches[i])add('b'+key+'.'+i);
      }
    }
    return delta;
  }).catch(()=>({}));
  const image=await page.screenshot({type:'jpeg',quality:85,scale:'css',timeout:6000,caret:'hide'}).catch(()=>null);
  if(!image){
    if(!page.isClosed()){
      console.warn('Capture interrupted',spec,line);
      // No image was saved for these first hits. Offer the counts again
      // at the next checkpoint, if this document is still active.
      await page.evaluate(()=>{delete (window as any).__bpSentHits;}).catch(()=>{});
    }
    return;
  }
  const firstHits:Record<string,string[]>={};
  for(const [file,ids] of Object.entries<string[]>(executed)){
    let done=linked.get(file);
    if(!done){done=new Set();linked.set(file,done);}
    for(const id of ids){
      if(!done.has(id)){done.add(id);(firstHits[file]??=[]).push(id);}
    }
  }
  seen.add(baseSignature);
  seen.add(signature);
  captured.set(page,seen);
  fs.writeFileSync(path.join(out,stem+'.jpg'),image);
  fs.writeFileSync(path.join(out,stem+'.json'),JSON.stringify({title:info.title,project:info.project.name,line,explicit,
    firstHits,sites:shot.sites,width:shot.width,height:shot.height,controls:shot.elements.length,labels:shot.labels,overflow:shot.overflow}));
}
