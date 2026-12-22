import {recordDiagnosticEvent} from '../core/diagnostics';

function loadSite() {
  return (require('./site') as typeof import('./site')).destinations;
}

// Metro keeps the second stage installed offline. Don't touch its screen
// getters while building the login tree. An early sign-in can skip warming.
export function useDestinations(needed:boolean) { return needed?loadSite():null; }

export function warmSiteAfterLogin() {
  const tasks=[
    ()=>loadSite().Catalog,
    ()=>require('./PageLayout'),
    ()=>require('./PortalHeader'),
    ()=>require('./BugButton'),
  ];
  let idle:number|undefined;
  function next(){
    idle=requestIdleCallback(()=>{
      // Leave failed imports to the normal screen error boundary. A
      // speculative import should never interrupt an in-progress sign-in.
      try { tasks.shift()?.(); } catch { return; }
      if(tasks.length)next();
    });
  }
  let frame=requestAnimationFrame(()=>{
    frame=requestAnimationFrame(()=>{
      recordDiagnosticEvent('native_login_ready');
      next();
    });
  });
  return ()=>{
    cancelAnimationFrame(frame);
    if(idle!==undefined)cancelIdleCallback(idle);
  };
}
export function EmbeddedPreview({element}:{element:HTMLElement}) {
  const Host=loadSite().EmbeddedGameHost;
  return <Host spec={JSON.parse(element.textContent||'null')}/>;
}
