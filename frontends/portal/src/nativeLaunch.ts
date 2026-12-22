import { Linking } from 'react-native';
import { recordDiagnosticEvent } from './core/diagnostics';
import { portal } from './core';
import { playerLink } from './core/links';
import { readLocalUiTest } from './platform/legacy';

let launch: Promise<{url: string | null; matchId?: string; bootstrap: Promise<void>}> | undefined;

export function nativeLaunch() {
  if (!launch) {
    const started=Date.now();
    const initialUrl=Linking.getInitialURL().then(url=>url??null,()=>null);
    const bootstrap=portal.bootstrap(undefined,readLocalUiTest(),initialUrl,true);
    // Bootstrap establishes the visitor's diagnostic scope synchronously,
    // clearing entries from before the API origin was known.
    recordDiagnosticEvent('native_launch',{startedAtMs:started});
    void bootstrap.catch(()=>{});
    launch=initialUrl.then(url=>{
      const target=url && playerLink(url,process.env.EXPO_PUBLIC_API_URL || 'https://buildplay.fun');
      return {url,matchId:target && target.kind==='match' ? target.id : undefined,bootstrap};
    });
  }
  return launch;
}
