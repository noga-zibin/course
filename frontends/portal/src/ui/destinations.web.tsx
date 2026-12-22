import React,{useEffect,useState} from 'react';
import {ActivityIndicator} from 'react-native';
import {installWebApp} from './webApp';
import type {destinations} from './site';

type Site=typeof destinations;
let site:Site|undefined;
let loading:Promise<Site>|undefined;

async function importSite() {
  // The compatibility loader supplies both scripts for embedded boards.
  // Once registered, Metro resolves the same import without fetching again.
  if(document.getElementById('declarative-spec')){
    await (window as Window & {buildPlayPreviewScripts?:Promise<void>}).buildPlayPreviewScripts;
  }
  return import('./portalSite');
}

function loadSite() {
  return loading??=importSite().then(module=>{
    site=module.destinations;
    performance.mark('buildplay-site-ready');
    // Registration precaches both scripts. Do it after the download so
    // the worker cannot start another copy while login is still painting.
    if(!document.getElementById('declarative-spec'))installWebApp();
    return site;
  }).catch(error=>{
    loading=undefined;
    throw error;
  });
}

export function warmSiteAfterLogin() {
  // Effects can run before the browser paints. Wait for a frame containing
  // the enabled login controls, then start the download without remounting them.
  if(site||loading)return;
  let frame=requestAnimationFrame(()=>{
    frame=requestAnimationFrame(()=>{
      performance.mark('buildplay-login-ready');
      void loadSite().catch(()=>{}); // A real navigation will retry.
    });
  });
  return ()=>cancelAnimationFrame(frame);
}

export function useDestinations(needed:boolean):Site|null {
  const [loaded,setLoaded]=useState<Site|undefined>(site);
  const [failure,setFailure]=useState<Error>();
  useEffect(()=>{
    if(!needed||loaded)return;
    if(site){setLoaded(site);return;}
    let active=true;
    void loadSite().then(result=>{if(active)setLoaded(result);},error=>{if(active)setFailure(error);});
    return ()=>{active=false;};
  },[needed,loaded]);
  if(needed&&failure&&!site)throw failure;
  return needed ? loaded??site??null : null;
}

export function EmbeddedPreview({element}:{element:HTMLElement}) {
  const Host=useDestinations(true)?.EmbeddedGameHost;
  return Host?<Host spec={JSON.parse(element.textContent||'null')}/>:<ActivityIndicator/>;
}
