import {unsupportedGoogleBrowser} from '../src/platform/google-identity';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { loginSession, callbackCode } from '../src/platform/browser-login-protocol';
import {safariLoginDestination} from '../src/platform/google-browser';
const session='s'.repeat(43), code='c'.repeat(43);
test('native login opens only the exact configured server portal session',()=>{
  for(const path of ['/auth/app-login','/portal']){
    const loginUrl=`https://buildplay.fun${path}#app-login=${session}`;
    assert.deepEqual(loginSession('https://buildplay.fun',{session_id:session,login_url:loginUrl}),{sessionId:session,loginUrl});
  }
  for(const target of [`https://evil.test/portal#app-login=${session}`,`https://buildplay.fun.evil.test/portal#app-login=${session}`,`https://buildplay.fun/elsewhere#app-login=${session}`,`https://buildplay.fun/portal#app-login=${'x'.repeat(43)}`,`https://buildplay.fun/portal?redirect=evil#app-login=${session}`,`https://attacker@buildplay.fun/portal#app-login=${session}`])assert.throws(()=>loginSession('https://buildplay.fun',{session_id:session,login_url:target}));
});
test('native browser handoff carries match attribution only in the validated fragment',()=>{
  const original=`https://buildplay.fun/auth/app-login#app-login=${session}`;
  const response={session_id:session,login_url:original};
  for(const [attribution,fragment] of [
    [{invite_token:'invite-code'},'invite=invite-code'],
    [{invite_match_id:'match-id'},'match=match-id'],
  ] as const){
    assert.equal(loginSession('https://buildplay.fun',response,attribution).loginUrl,`${original}&${fragment}`);
  }
  assert.throws(()=>loginSession('https://buildplay.fun',{...response,login_url:`${original}&invite=unexpected`},{invite_token:'invite-code'}));
});
test('callback must deliver a fresh authorization code for the exact initiating session',()=>{
  assert.equal(callbackCode(session,`buildplay://auth?session=${session}&code=${code}`),code);
  for(const callback of [`buildplay://auth?session=${session}`,`buildplay://auth?session=${session}&code=short`,`buildplay://auth?session=${'x'.repeat(43)}&code=${code}`,`https://buildplay.fun/auth?session=${session}&code=${code}`,`buildplay://attacker@auth?session=${session}&code=${code}`,`buildplay://auth?session=${session}&code=${code}&code=${code}`,`buildplay://auth?session=${session}&code=${code}&verifier=never-in-url`])assert.throws(()=>callbackCode(session,callback));
});
test('invalid URL diagnostics never echo callback secrets',()=>{
  try{callbackCode(session,`invalid callback ${code}`);assert.fail('must reject');}catch(error){assert.doesNotMatch(String(error),new RegExp(code));}
});

test('Google skips embedded browsers and stays available in browser tabs and home screen apps', () => {
  const webView = 'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Mobile/15E148';
  const safari = webView + ' Safari/604.1';
  assert.ok(unsupportedGoogleBrowser(webView, false, true));
  assert.ok(unsupportedGoogleBrowser(safari + ' ChatGPT/1.0', false, true));
  assert.ok(!unsupportedGoogleBrowser(webView, true, true));
  assert.ok(!unsupportedGoogleBrowser(safari, false, true));
  assert.ok(!unsupportedGoogleBrowser(webView + ' FxiOS/100', false, true));
  assert.ok(!unsupportedGoogleBrowser(webView + ' CriOS/100', false, true));
  assert.ok(unsupportedGoogleBrowser('Mozilla/5.0 (Linux; Android 15; Pixel; wv) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36',false,false));
  assert.ok(!unsupportedGoogleBrowser('Mozilla/5.0 (Linux; Android 15; Pixel) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36',false,false));
});

test('Safari recovery rebuilds public destinations and drops login and private route state', () => {
  const origin='https://buildplay.fun';
  for (const [path,expected] of [
    ['/game/public-game?return_to=https://example.test#link-oauth=fixture','/game/public-game'],
    ['/community/public-game/3?code=fixture','/community/public-game/3'],
    ['/tournament/public-event?tier=regular&token=fixture#link-email=fixture','/tournament/public-event?tier=regular#signin=google'],
    ['/auth/app-login#app-login=fixture','/portal'],
    ['/portal#chat=private-thread','/portal'],
    ['/invite/private-code','/portal'],
    ['//example.test?return_to=fixture','/portal'],
  ]) {
    assert.equal(safariLoginDestination(new URL(origin+path)),origin+expected);
  }
});
