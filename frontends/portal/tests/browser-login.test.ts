import {browserDestination, embeddedIOSBrowser, safariHref} from '../src/platform/google-browser';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { loginSession, callbackCode } from '../src/platform/browser-login-protocol';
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

test('iOS Google sign-in distinguishes embedded browsers and home screen apps from normal tabs', () => {
  const webView = 'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Mobile/15E148';
  const safari = webView + ' Safari/604.1';
  assert.ok(embeddedIOSBrowser(webView, false));
  assert.ok(embeddedIOSBrowser(safari + ' ChatGPT/1.0', false));
  assert.ok(!embeddedIOSBrowser(webView, true));
  assert.ok(!embeddedIOSBrowser(safari, false));
  assert.ok(!embeddedIOSBrowser(webView + ' FxiOS/100', false));
});

test('Safari receives only the validated current player destination', () => {
  const origin = 'https://buildplay.fun';
  for (const [path, safe] of [
    ['/', '/'],
    ['/game/tic-tac-toe?token=no#ticket=no', '/game/tic-tac-toe'],
    ['/match/abcd?redirect=https://example.com', '/match/abcd'],
    ['/portal?next=//example.com#match=abc&ticket=no', '/portal#match=abc'],
    ['/portal#chats', '/portal#chats'],
    ['/portal?next=//example.com#achievements', '/portal#record'],
    ['/tournament/tic-tac-toe?tier=regular&code=no', '/tournament/tic-tac-toe?tier=regular#signin=google'],
    ['/tournament/tic-tac-toe?utm_source=facebook&utm_campaign=tournament_promotion&facebook_group=Board%20%26%20Games&next=//example.com#ticket=no',
      '/tournament/tic-tac-toe?utm_source=facebook&utm_medium=social&utm_campaign=tournament_promotion&facebook_group=Board+%26+Games#signin=google'],
    ['/tournament/tic-tac-toe?facebook_group=Unverified', '/tournament/tic-tac-toe#signin=google'],
    ['//example.com', '/portal'],
    ['/portal#game=//example.com', '/portal'],
  ]) {
    const url = browserDestination(origin + path, origin);
    assert.equal(url, origin + safe);
    assert.equal(safariHref(url!), 'x-safari-https://buildplay.fun' + safe);
  }
  for (const url of [
    'https://other.example/portal', 'https://name:password@buildplay.fun/portal',
    origin + '/portal#link-oauth=provider&ticket=no', origin + '/portal#link-email=no',
    origin + '/auth/app-login#app-login=no', origin + '/portal#app-login=no',
  ]) assert.equal(browserDestination(url, origin), null);
});
