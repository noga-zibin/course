import {createGame,uniqueName} from './helpers';
import {test,expect} from '@playwright/test';

test('a game deep link requires login and resumes at the requested game',async({page,request,baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Account checks require a disposable loopback server.');
  const game=await createGame(request,uniqueName('Account-required game'));
  await page.goto(`/game/${game}`);
  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  await expect(login).toBeVisible();
  for(const mode of ['play-computer','play-online','play-pass']){
    await expect(page.getByTestId(mode)).toHaveCount(0);
  }
  await login.getByRole('button',{name:'Continue with: Guest',exact:true}).click();
  await login.getByRole('textbox').fill('Guest player');
  await login.getByRole('button',{name:'Continue as guest',exact:true}).click();
  await expect(login).toBeHidden();
  await expect(page).toHaveURL(new RegExp(`/game/${game}$`));
  await page.getByTestId('play-pass').getByRole('button').click();
  await expect(page.getByTestId('game-stage')).toBeVisible();
});

test('the legacy single-player route stays locked while signed out',async({page,baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Account checks require a disposable loopback server.');
  await page.goto('/portal#local');
  await expect(page.getByRole('dialog',{name:'Log in',exact:true})).toBeVisible();
  for(const mode of ['Pass and play','Practice with a computer']){
    await expect(page.getByRole('button',{name:mode,exact:true})).toHaveCount(0);
  }
  await expect(page).toHaveURL(/#local$/);
  await expect(page.getByTestId('game-stage')).toHaveCount(0);
});
