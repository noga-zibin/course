import {expect, test} from '@playwright/test';
import {createGame, createUser, loginAs, uniqueName} from './helpers';

test('Build starts a game or report in one conversation and follows the selected game',async({page,request})=>{
  const user=await createUser(request,uniqueName('Build'));
  await loginAs(page,user);
  const id='a'.repeat(32),text='Improve the board contrast.',path='/me/feedback/'+id;
  const gameId=await createGame(request,uniqueName('Build link'));
  let sent=false;
  await page.route('**/bug-reports',route=>{
    expect(route.request().postDataJSON()).toMatchObject({text,diagnostics:{},attachments:[
      {name:'board-notes.txt',mime:'text/plain',data:Buffer.from('Use a purple board.').toString('base64')}]});
    sent=true;
    return route.fulfill({status:201,json:{id,status:'open'}});
  });
  await page.route('**'+path,route=>route.fulfill({json:{id,text,state:'open',milestones:[],created_at:new Date().toISOString()}}));
  await page.route('**'+path+'/events?*',route=>route.fulfill({json:{total:0,items:[],state:'investigating',
    build_stage:'designing',game_id:gameId,game_name:'Board'}}));
  const requests:string[]=[];
  page.on('request',request=>requests.push(new URL(request.url()).pathname));
  await page.goto('/portal#build');
  const input=page.getByRole('textbox',{name:'What would you like to do?'});
  await input.fill(text);
  const [files]=await Promise.all([page.waitForEvent('filechooser'),page.getByRole('button',{name:'Add attachment'}).click()]);
  await files.setFiles({name:'board-notes.txt',mimeType:'text/plain',buffer:Buffer.from('Use a purple board.')});
  const start=page.getByRole('button',{name:'Start conversation'});
  await start.click();
  await page.getByRole('dialog').getByRole('button',{name:'Cancel'}).click();
  expect(sent).toBe(false);
  await expect(input).toHaveValue(text);
  await start.click();
  await page.getByRole('button',{name:'Allow and send',exact:true}).click();
  await expect(page.getByTestId('build-stage')).toHaveText('Building the game');
  await expect(page.getByRole('link',{name:'Play Board'})).toHaveAttribute('href','/game/'+gameId);
  await expect(page.getByTestId('conversation-history').getByRole('button',{name:'Delete conversation'})).toBeVisible();
  expect(requests).not.toContain('/me/game-builds');
});
