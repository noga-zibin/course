export async function captureBugScreenshot():Promise<string> {
  const reporter=(window as Window & {SiteBugReporter?:{captureTab?:()=>Promise<HTMLCanvasElement|null>}}).SiteBugReporter;
  // The browser permission prompt is user-paced. Bound the actual capture work.
  const frame=await reporter?.captureTab?.();
  let timer:ReturnType<typeof setTimeout>|undefined;
  try {
    return await Promise.race([renderBugScreenshot(frame),new Promise<never>((_,reject)=>{
      timer=setTimeout(()=>reject(new Error('Screenshot capture timed out. You can still send the report.')),8000);
    })]);
  } finally {
    clearTimeout(timer);
  }
}

export async function renderBugScreenshot(frame?:HTMLCanvasElement|null):Promise<string> {
  if(frame){
    try{return encodeScreenshot(frame);}catch{/* Fall back to the DOM capture if the frame cannot be encoded. */}
  }
  return captureDomScreenshot();
}

/** Rasterize the viewport after preserving nested native-web scroll positions.
 * html-to-image clones styles and inputs, but omits scrollTop/scrollLeft. */
async function captureDomScreenshot():Promise<string> {
  const {toSvg}=require('html-to-image') as typeof import('html-to-image');
  const width=window.innerWidth,height=window.innerHeight,scale=Math.min(1,1280/width,1600/height);
  const pageLeft=window.scrollX,pageTop=window.scrollY;
  const scrolls:Array<{node:Element;id:string;top:number;left:number}>=[];
  const offscreenRows=new Set<Element>();
  for(const node of [document.body,...Array.from(document.body.querySelectorAll('*'))]) {
    // Keep the measured row box so scrolled content stays in place. Skip
    // cloning styles and embedding covers for its offscreen children.
    if(node.hasAttribute('data-bug-capture-row')){
      const rect=node.getBoundingClientRect();
      if(rect.bottom<=0||rect.top>=height)offscreenRows.add(node);
    }
    // The document offset already includes a body used as the scroll root.
    if(node===document.scrollingElement)continue;
    if(node.scrollTop||node.scrollLeft){const id=String(scrolls.length);scrolls.push({node,id,top:node.scrollTop,left:node.scrollLeft});node.setAttribute('data-bug-scroll-id',id);}
  }
  const chatPhotos:Array<{node:HTMLImageElement;id:string;snapshot:string}>=[];
  for(const node of document.querySelectorAll<HTMLImageElement>('img[data-bug-chat-media]')){
    const rect=node.getBoundingClientRect();
    if(!node.complete||!node.naturalWidth||!rect.width||!rect.height||
        rect.right<=0||rect.bottom<=0||rect.left>=width||rect.top>=height||
        node.closest('[data-private="true"],[data-bug-overlay]'))continue;
    // Use decoded pixels at capture size. The cloned tree can then render
    // private blob images without decoding the original attachment again.
    const ratio=Math.min(1,Math.max(rect.width,rect.height)/Math.max(node.naturalWidth,node.naturalHeight),1600/Math.max(node.naturalWidth,node.naturalHeight));
    const raster=document.createElement('canvas');
    raster.width=Math.max(1,Math.round(node.naturalWidth*ratio));
    raster.height=Math.max(1,Math.round(node.naturalHeight*ratio));
    const context=raster.getContext('2d');
    if(!context)continue;
    try{
      context.drawImage(node,0,0,raster.width,raster.height);
      const snapshot=raster.toDataURL('image/png'),id=String(chatPhotos.length);
      node.setAttribute('data-bug-chat-photo-id',id);
      chatPhotos.push({node,id,snapshot});
    }catch{
      // Leave images the browser cannot read to the standard capture path.
    }
  }
  let svg:string;
  try {
    svg=await toSvg(document.body,{width,height,backgroundColor:'#10141f',skipFonts:true,
      imagePlaceholder:'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==',
      filter:node=>!(node.parentElement&&offscreenRows.has(node.parentElement))&&
        !(node instanceof Element&&(['NOSCRIPT','SCRIPT'].includes(node.tagName)||node.hasAttribute('data-bug-overlay')||node.getAttribute('type')==='password'||node.getAttribute('data-private')==='true')),
    });
  } finally {
    for(const {node} of scrolls)node.removeAttribute('data-bug-scroll-id');
    for(const {node} of chatPhotos)node.removeAttribute('data-bug-chat-photo-id');
  }
  const documentCopy=new DOMParser().parseFromString(decodeURIComponent(svg.slice(svg.indexOf(',')+1)),'image/svg+xml');
  for(const {id,snapshot} of chatPhotos){
    const photo=documentCopy.querySelector(`[data-bug-chat-photo-id="${id}"]`);
    if(photo){
      photo.removeAttribute('data-bug-chat-photo-id');
      photo.removeAttribute('srcset');
      photo.setAttribute('src',snapshot);
    }
  }
  for(const {id,top,left} of scrolls) {
    const container=documentCopy.querySelector(`[data-bug-scroll-id="${id}"]`);if(!container)continue;
    // Translating children preserves flex layout and clipping without changing
    // any live UI. Every direct child moves by the same scroll offset.
    for(const child of Array.from(container.children)) {
      const element=child as HTMLElement;element.style.transform=`translate(${-left}px, ${-top}px) ${element.style.transform==='none'?'':element.style.transform}`;
    }
    container.removeAttribute('data-bug-scroll-id');
  }
  if(pageTop||pageLeft){
    const body=documentCopy.querySelector('body');
    for(const child of Array.from(body?.children??[])){
      const element=child as HTMLElement;
      if(element.style.position==='fixed')continue;
      element.style.transform=`translate(${-pageLeft}px, ${-pageTop}px) ${element.style.transform==='none'?'':element.style.transform}`;
    }
  }
  const image=new window.Image();image.src=`data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(documentCopy))}`;
  await image.decode();
  const canvas=document.createElement('canvas');canvas.width=Math.round(width*scale);canvas.height=Math.round(height*scale);
  const context=canvas.getContext('2d');if(!context)throw new Error('Screenshot capture is unavailable in this browser.');
  context.drawImage(image,0,0,canvas.width,canvas.height);
  return encodeScreenshot(canvas);
}

function encodeScreenshot(canvas:HTMLCanvasElement):string {
  for(const quality of [.7,.45,.25,.1]) {const result=canvas.toDataURL('image/jpeg',quality);if(result.length<=500000)return result;}
  const small=document.createElement('canvas');small.width=Math.round(canvas.width/2);small.height=Math.round(canvas.height/2);
  const smallContext=small.getContext('2d');if(!smallContext)throw new Error('Screenshot capture is unavailable in this browser.');
  smallContext.drawImage(canvas,0,0,small.width,small.height);
  const result=small.toDataURL('image/jpeg',.35);if(result.length<=500000)return result;
  throw new Error('The screenshot is too large. You can still send the report.');
}
