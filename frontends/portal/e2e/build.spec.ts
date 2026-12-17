import {expect, test} from '@playwright/test';
import {createGame, createUser, expectReplyAboveKeyboard, loginAs, selectDrawerItem, uniqueName} from './helpers';

test('Build lists earlier conversations, follows progress and reopens a game for revisions', async ({page, request}) => {
  const user = await createUser(request, uniqueName('Builder'));
  await loginAs(page, user);
  const id = 'builder-example-01';
  const title = uniqueName('Three Squares');
  const gameId = await createGame(request, title);
  const gamePath = '/game/' + gameId;
  const prompt = 'Make ' + title + ', a game about claiming squares.';
  const [now, recent, older] = await page.evaluate(() =>
    [new Date(2026, 11, 15, 16), new Date(2026, 11, 15, 12, 34), new Date(2026, 11, 11, 12, 34)].map(date => date.getTime()),
  );
  await page.clock.setFixedTime(now);
  const base = {id, title, game_id: null as string | null, updated_at: recent / 1000};
  const kept = {...base, id: 'builder-example-02', title: 'Keep this conversation', stage: 'awaiting_reply', updated_at: older / 1000};
  const userTurn = {sequence: 0, role: 'user', text: prompt};
  let opened = true;
  let thread = {...base, stage: 'checking_catalog', active: true, before: null,
                messages: [userTurn] as Array<typeof userTurn & {links?: {id: string; name: string}[]}>};
  await page.route('**/me/game-builds**', async route => {
    const req = route.request();
    const url = new URL(req.url());
    if (req.method() === 'GET' && url.pathname === '/me/game-builds') {
      return route.fulfill({json: {available: true, next_cursor: null, items: opened ? [thread, kept] : [kept]}});
    }
    if (req.method() === 'POST' && url.pathname.endsWith('/messages')) {
      expect(req.postDataJSON().text).toBe('Use an L-shaped board.');
      thread = {...thread, game_id: gameId, stage: 'ready', active: false,
                messages: [...thread.messages, {sequence: 2, role: 'user', text: 'Use an L-shaped board.'}]};
    }
    if (req.method() === 'DELETE') {
      expect(url.pathname).toBe('/me/game-builds/' + id);
      opened = false;
      return route.fulfill({status: 204});
    }
    return route.fulfill({json: thread});
  });
  await page.goto('/portal');
  await selectDrawerItem(page, 'build');
  await expect(page.getByRole('heading',{name:'Build',exact:true})).toBeVisible();
  await page.getByTestId('build-conversation-'+id).getByRole('button',{name:/^Three Squares/}).click();
  await expect(page).toHaveURL(/#build=builder-example-01$/);
  await expect(page.getByTestId('build-stage')).toHaveText('Checking the game catalog');
  thread = {...thread, stage: 'awaiting_reply', active: false, messages: [userTurn, {
    sequence: 1, role: 'assistant', text: 'How should it differ from Square Game?',
    links: [{id: 'square-game', name: 'Square Game'}],
  }]};
  await expect(page.getByRole('link', {name: 'Square Game'})).toHaveAttribute('href', '/game/square-game');
  await page.getByRole('textbox', {name: 'Reply to the builder'}).fill('Use an L-shaped board.');
  await page.getByRole('button', {name: 'Send', exact: true}).click();
  await page.getByRole('button',{name:'Allow and send',exact:true}).click();
  const play = {name: 'Play ' + title, exact: true};
  await expect(page.getByRole('link', play)).toHaveAttribute('href', gamePath);
  await page.getByRole('button', {name: 'Back to Build'}).click();
  const builtCard = page.getByTestId('build-conversation-' + id);
  const pendingCard = page.getByTestId('build-conversation-' + kept.id);
  await expect(builtCard.getByText('12:34 PM', {exact: true})).toBeVisible();
  await expect(pendingCard.getByText('Friday', {exact: true})).toBeVisible();
  await expect(pendingCard.getByRole('link')).toHaveCount(0);
  await expect(builtCard.getByRole('link', play)).toHaveAttribute('href', gamePath);
  await builtCard.getByRole('link', play).click();
  await expect(page).toHaveURL(new RegExp(gamePath + '$'));
  await expect(page.getByRole('heading', {name: title, exact: true})).toBeVisible();
  await selectDrawerItem(page, 'build');
  await builtCard.getByRole('button', {name: /^Three Squares/}).click();
  await expect(page.getByRole('textbox', {name: 'What would you like to change?'})).toBeVisible();
  await page.getByRole('button', {name: 'Back to Build'}).click();
  const remove = page.getByRole('button', {name: 'Delete conversation: ' + title});
  await remove.click();
  const confirm = page.getByRole('dialog');
  await expect(confirm.getByRole('heading', {name: 'Delete conversation?'})).toBeVisible();
  await confirm.getByRole('button', {name: 'Cancel'}).click();
  await expect(remove).toBeVisible();
  await remove.click();
  await confirm.getByRole('button', {name: 'Delete conversation', exact: true}).click();
  await expect(remove).toHaveCount(0);
  const keep = page.getByRole('button', {name: 'Delete conversation: Keep this conversation'});
  await expect(keep).toBeVisible();
  await page.reload();
  await expect(keep).toBeVisible();
  await expect(remove).toHaveCount(0);
  await selectDrawerItem(page,'account');
  const settings=page.getByRole('dialog',{name:'Your account',exact:true});
  await settings.getByRole('button',{name:'Withdraw builder consent'}).click();
  await expect(settings.getByText(/BuildPlay will ask before sharing/)).toBeVisible();
  await settings.getByRole('button',{name:'Close dialog',exact:true}).click();

});

test('Build keeps progress and the reply visible while only the messages scroll', async ({page, request}) => {
  const user = await createUser(request, uniqueName('Build reply'));
  await loginAs(page, user);
  const id = 'builder-keyboard-01';
  const path = '/me/game-builds/' + id;
  let thread = {
    id, title: 'Chess variant discussion', game_id: null, updated_at: 1,
    stage: 'awaiting_reply', active: false, before: null,
    messages: Array.from({length: 12}, (_, sequence) => ({
      sequence, role: 'assistant', text: `Draft update ${sequence}. ` + 'Here is another rule to review. '.repeat(12),
    })),
  };
  await page.route('**' + path, route => route.fulfill({json: thread}));
  await page.route('**' + path + '/messages', route => {
    thread = {...thread, stage: 'designing', active: true, messages: [
      ...thread.messages, {sequence: 12, role: 'user', text: route.request().postDataJSON().text},
    ]};
    return route.fulfill({json: thread});
  });
  await page.setViewportSize({width: 390, height: 844});
  await page.goto('/portal#build=' + id);

  const input = page.getByRole('textbox', {name: 'Reply to the builder'});
  const send = page.getByRole('button', {name: 'Send', exact: true});
  const history = page.getByTestId('conversation-history');
  await expect(history.getByText(/^Draft update 11\./)).toBeInViewport();
  await expect.poll(() => history.evaluate(node =>
    node.scrollTop > 0 && node.scrollHeight - node.clientHeight - node.scrollTop <= 2,
  )).toBe(true);
  const stage = page.getByTestId('build-stage');
  const title = page.getByRole('heading', {name: thread.title});
  await expect(title).toBeInViewport({ratio: 1});
  await expect(stage).toBeInViewport({ratio: 1});
  const stagePosition = await stage.boundingBox();
  // React Native Web overrides scrollTo with its own argument order.
  await history.evaluate(node => { node.scrollTop = 0; });
  await expect(history.getByText(/^Draft update 0\./)).toBeInViewport();
  await expect(stage).toHaveText('Waiting for your reply');
  expect(await stage.boundingBox()).toEqual(stagePosition);
  await history.evaluate(node => { node.scrollTop = node.scrollHeight; });
  await expect(history.getByText(/^Draft update 11\./)).toBeInViewport();
  await input.fill('Keep the opening rules.');
  await expectReplyAboveKeyboard(page, input, send);

  const sent = page.waitForRequest(r => r.method() === 'POST' && new URL(r.url()).pathname === path + '/messages');
  await send.click();
  await page.getByRole('button',{name:'Allow and send',exact:true}).click();
  expect((await sent).postDataJSON().text).toBe('Keep the opening rules.');
  await expect(stage).toHaveText('Building the game');
  await expect.poll(() => stage.evaluate(node => {
    const rect = node.getBoundingClientRect();
    const view = window.visualViewport!;
    const toolbar = document.querySelector('[data-match-controls="docked"]');
    return !!toolbar && rect.top >= toolbar.getBoundingClientRect().bottom && rect.bottom <= view.offsetTop + view.height;
  })).toBe(true);
  await expect(history.getByText('Keep the opening rules.')).toBeInViewport();
});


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
});
