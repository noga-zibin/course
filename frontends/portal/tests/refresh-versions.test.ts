import {test} from 'node:test';
import assert from 'node:assert/strict';
import {PortalApi} from '../src/core/api';
import {CLOCK,VERSION} from '../src/core/refresh-versions';
import {enablePacing,pacedFetch} from '../src/core/request-pacing';

test('bodyless reads restore the right account, locale and clock without reusing mutable objects',async()=>{
  const tag='a'.repeat(32);
  const sent:(string|null)[]=[];
  let locale='en';
  const api=new PortalApi('https://example.test',()=>locale,async (_input,init)=>{
    const version=new Headers(init?.headers).get(VERSION);
    sent.push(version);
    if(version===tag)return new Response(null,{status:204,headers:{[VERSION]:tag,[CLOCK]:'later'}});
    return Response.json({server_time:'initial',state:{server_time:'game data'}},{headers:{[VERSION]:tag}});
  });
  const read=(id:string)=>api.request('GET','/matches/abc',undefined,{id,password:'fixture',display_name:id});
  const first=await read('a');
  first.state.server_time='decorated';
  assert.deepEqual(await read('a'),{server_time:'later',state:{server_time:'game data'}});
  await read('b');
  locale='fr';
  await read('a');
  api.clearRefreshCache();
  await read('a');
  await api.request('POST','/matches/abc/moves',{move:1});
  assert.deepEqual(sent,['0',tag,'0','0','0',null]);
});

test('only an unusable auth 204 gets one request without the version header', async () => {
  const sent:(string|null)[] = [];
  const a='a'.repeat(32), b='b'.repeat(32);
  const empty=(version:string)=>new Response(null,{status:204,headers:{[VERSION]:version}});
  const config=(version:string)=>Response.json({google_client_id:version},{headers:{[VERSION]:version}});
  const replies=[empty(a),config(a),empty(a),empty(b),config(b),empty(a),empty(b)];
  const api=new PortalApi('https://auth.test',()=> 'en',async (_url,init)=>{
    sent.push(new Headers(init?.headers).get(VERSION));
    return replies.shift()!;
  });
  const read=()=>api.request('GET','/auth/config');
  assert.equal((await read()).google_client_id,a);
  assert.equal((await read()).google_client_id,a);
  assert.equal((await read()).google_client_id,b);
  await assert.rejects(read(),/Invalid server response/);
  assert.deepEqual(sent,['0',null,a,a,null,b,null]);
});

test('paced reads keep distinct versions even in an entirely empty batch',async()=>{
  const a='a'.repeat(32),b='b'.repeat(32);
  const base='https://batch.test';
  const fetcher:typeof fetch=async (input,init)=>{
    if(!String(input).includes('/batch?'))return Response.json({});
    assert.equal(new Headers(init?.headers).get(VERSION),a+','+b);
    return new Response(null,{status:204,headers:{[VERSION]:a+','+b,[CLOCK]:'later,-'}});
  };
  enablePacing(fetcher,base);
  const read=(path:string,tag:string)=>pacedFetch(fetcher,base,path,{
    method:'GET',headers:{[VERSION]:tag},signal:new AbortController().signal,
  });
  const [,board,profile]=await Promise.all([read('/users','0'),read('/matches/abc',a),read('/users/abc',b)]);
  assert.equal(board.status,204);
  assert.equal(board.headers.get(CLOCK),'later');
  assert.equal(profile.status,204);
  assert.equal(profile.headers.get(VERSION),b);
  assert.equal(profile.headers.get(CLOCK),null);
});
