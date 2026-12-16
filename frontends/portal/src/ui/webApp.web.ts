let installed = false;
let prompt:any=null;

export function installWebApp() {
  if (installed || document.querySelector('meta[name="local-preview"]')) return;
  installed = true;
  window.addEventListener('beforeinstallprompt',event=>{event.preventDefault();prompt=event;});
  if('serviceWorker' in navigator) void navigator.serviceWorker.register('/portal-worker.js',{scope:'/',updateViaCache:'none'}).catch(()=>{});
}
export async function installPrompt() {if(!prompt)return false;await prompt.prompt();prompt=null;return true;}
