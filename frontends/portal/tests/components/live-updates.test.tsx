import {expect,jest,test} from '@jest/globals';
import {LiveChannel,liveMatchId} from '../../src/core/live';

test('subscribe to the board only after the server acknowledges creation',()=>{
  const lobby={id:'new-lobby',cloud_pending:true};
  expect(liveMatchId(lobby)).toBeUndefined();
  expect(liveMatchId({...lobby,cloud_pending:false})).toBe(lobby.id);
  expect(liveMatchId({id:'local',localMode:'pass'})).toBeUndefined();
  expect(liveMatchId({id:'spectator'})).toBe('spectator');
});

test('native subscription catches up, backs off to 10 seconds, and restores fast polling on loss',async()=>{
  jest.useFakeTimers();
  const channel=new LiveChannel();
  const reads=jest.fn(async()=>{});
  const stop=channel.poll(['board'],reads,400);
  const send=jest.fn(), close=jest.fn();
  const socket={send,close} as unknown as WebSocket;
  const open=jest.fn((_url:string)=>socket);
  const disconnect=channel.connect('https://example.test',async()=>({token:'single-use'}),open);
  const frame=(data:string)=>socket.onmessage!({data} as MessageEvent);
  try {
    await jest.advanceTimersByTimeAsync(400);
    expect(reads).toHaveBeenCalledTimes(2);
    expect(open).toHaveBeenCalledWith('wss://example.test/v2/live');
    socket.onopen!({} as Event);
    expect(send).toHaveBeenCalledWith('single-use');
    frame('ready');
    await jest.advanceTimersByTimeAsync(0);
    expect(reads).toHaveBeenCalledTimes(3);
    frame('chat');
    await jest.advanceTimersByTimeAsync(9999);
    expect(reads).toHaveBeenCalledTimes(3);
    await jest.advanceTimersByTimeAsync(1);
    expect(reads).toHaveBeenCalledTimes(4);
    frame('board,matches');
    await jest.advanceTimersByTimeAsync(0);
    expect(reads).toHaveBeenCalledTimes(5);
    // Missing heartbeats must also restore the old cadence without onclose.
    await jest.advanceTimersByTimeAsync(12_401);
    expect(close).toHaveBeenCalledTimes(1);
    expect(reads).toHaveBeenCalledTimes(8);
    await jest.advanceTimersByTimeAsync(1200);
    expect(open).toHaveBeenCalledTimes(2);
  } finally {stop();disconnect();jest.useRealTimers();}
});

test('switching boards reconciles Matches once without a second catalog load',async()=>{
  jest.useFakeTimers();
  const channel=new LiveChannel();
  const socket={close:jest.fn()} as unknown as WebSocket;
  const disconnect=channel.connect('https://example.test',async()=>({token:'ticket'}),()=>socket);
  const catalog=jest.fn(async()=>{}), matches=jest.fn(async()=>{});
  const stopCatalog=channel.poll([],catalog,5000,1000);
  const stopMatches=channel.poll(['matches'],matches,Infinity,500);
  try {
    await jest.advanceTimersByTimeAsync(50);
    socket.onmessage!({data:'ready'} as MessageEvent);
    await jest.advanceTimersByTimeAsync(949);
    expect(matches).toHaveBeenCalledTimes(1);
    expect(catalog).not.toHaveBeenCalled();
    await jest.advanceTimersByTimeAsync(1);
    expect(catalog).toHaveBeenCalledTimes(1);
    disconnect();
    await jest.advanceTimersByTimeAsync(4999);
    expect(catalog).toHaveBeenCalledTimes(1);
    await jest.advanceTimersByTimeAsync(1);
    expect(catalog).toHaveBeenCalledTimes(2);
  } finally {stopCatalog();stopMatches();disconnect();jest.useRealTimers();}
});

test('notification bursts use a fixed window without delaying the board',async()=>{
  jest.useFakeTimers();
  const channel=new LiveChannel();
  const socket={close:jest.fn()} as unknown as WebSocket;
  const disconnect=channel.connect('http://localhost',async()=>({token:'ticket'}),()=>socket);
  const notifications=jest.fn(async()=>{}), board=jest.fn(async()=>{});
  const stop=channel.poll(['notifications'],notifications,8000,0,250);
  const stopBoard=channel.poll(['board'],board,400);
  try {
    await jest.advanceTimersByTimeAsync(0);
    socket.onmessage!({data:'ready'} as MessageEvent);
    for(let i=0;i<5;i++){
      await jest.advanceTimersByTimeAsync(49);
      socket.onmessage!({data:'board,notifications'} as MessageEvent);
    }
    await jest.advanceTimersByTimeAsync(1);
    expect(board).toHaveBeenCalledTimes(7);
    expect(notifications).toHaveBeenCalledTimes(1);
    await jest.advanceTimersByTimeAsync(4);
    expect(notifications).toHaveBeenCalledTimes(2);
    socket.onmessage!({data:'notifications'} as MessageEvent);
    stop();
    await jest.advanceTimersByTimeAsync(1000);
    expect(notifications).toHaveBeenCalledTimes(2);
  } finally {stop();stopBoard();disconnect();jest.useRealTimers();}
});

test('a burst during an in-flight read queues just one follow-up and cleanup ignores old frames',async()=>{
  jest.useFakeTimers();
  const channel=new LiveChannel();
  const socket={close:jest.fn()} as unknown as WebSocket;
  const disconnect=channel.connect('http://localhost',async()=>({token:'ticket'}),()=>socket);
  let finish!:()=>void;
  const reads=jest.fn(()=>new Promise<void>(resolve=>{finish=resolve;}));
  const stop=channel.poll(['chat'],reads,2000);
  try {
    await jest.advanceTimersByTimeAsync(0);
    for(const data of ['ready','chat','chat'])socket.onmessage!({data} as MessageEvent);
    expect(reads).toHaveBeenCalledTimes(1);
    finish();
    await jest.advanceTimersByTimeAsync(1);
    expect(reads).toHaveBeenCalledTimes(2);
    stop();disconnect();finish();
    socket.onmessage!({data:'chat'} as MessageEvent);
    await jest.advanceTimersByTimeAsync(20_000);
    expect(reads).toHaveBeenCalledTimes(2);
  } finally {stop();disconnect();jest.useRealTimers();}
});
