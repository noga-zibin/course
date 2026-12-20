import fs from 'node:fs';
import path from 'node:path';
import type {BrowserContext,Page} from '@playwright/test';

export const challengeGame={date:'2026-12-18',game_id:'tictactoe',game_name:'Tic-tac-toe',game_version:1};

export async function stubDailyChallenge(page:Page|BrowserContext,status:string){
  const fixture=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../../../games/declarative/tictactoe.json'),'utf8'));
  const result={kind:'win',margin:1,moves:5,rank:1,prize_tokens:30};
  await page.route('**/games/tictactoe/versions/1/cover',route=>route.fulfill({
    contentType:'image/svg+xml',body:fixture.images[0].svg,
  }));
  await page.route('**/daily-seed/today',route=>route.fulfill({json:{
    ...challengeGame,seed:42,prize_pool_tokens:60,prizes:[30,20,10],status,attempt_match_id:null,
    streak:{current:3,best:5},result:status==='ranked'?result:null,
  }}));
  return result;
}
