// Game votes: finish a match against the computer, rate it 👍 on the end-of-match card,
// change to 👎 with a comment on the game's details page, and verify the public rating.
import fs from 'node:fs';
import {stubDailyChallenge} from './daily-challenge';
import path from 'node:path';
import {test, expect, type APIRequestContext, type Page} from '@playwright/test';
import {createGame, createUser, expectCompactPuzzle, expectPaintedMarks, loginAs, chooseComputerDifficulty, showFully} from './helpers';

const EVIDENCE = process.env.GAME_VOTES_EVIDENCE_DIR;
// Optional extra viewport for screenshots (e.g. "844x390" for an iPhone held sideways).
const VIEWPORT = /^\d+x\d+$/.test(process.env.GAME_VOTES_VIEWPORT || '')
  ? process.env.GAME_VOTES_VIEWPORT!.split('x').map(Number) : undefined;
const headers = (user: any) => ({'X-User-Id': user.id, 'X-User-Password': user.password});

async function shot(page: Page, name: string, project: string) {
  if (!EVIDENCE) return;
  fs.mkdirSync(EVIDENCE, {recursive: true});
  const size = VIEWPORT ? `-${VIEWPORT.join('x')}` : '';
  await page.screenshot({path: path.join(EVIDENCE, `votes-${name}-${project}${size}.png`)});
}

/** Two seeded players finish a tic-tac-toe match through the API (cells in order:
 * the first player completes the 2-4-6 diagonal), so both may vote. */
async function finishOnline(request: APIRequestContext, gameId: string, first: any, second: any): Promise<string> {
  const created = await request.post('/matches', {headers: headers(first), data: {game_id: gameId, target_player_count: 2}});
  expect(created.status(), await created.text()).toBe(201);
  const match = (await created.json()).id;
  const joined = await request.post(`/matches/${match}/join`, {headers: headers(second)});
  expect(joined.ok(), await joined.text()).toBeTruthy();
  for (let cell = 0; cell < 9; cell++) {
    const state = await (await request.get(`/matches/${match}`, {headers: headers(first)})).json();
    if (state.status === 'over') break;
    const mover = state.players.find((player: any) => player.player_index === state.turn_of_player_indices[0]);
    const who = mover.user_id === first.id ? first : second;
    const moved = await request.post(`/matches/${match}/moves`, {headers: headers(who), data: {move: {cell}, expected_move_count: state.move_count}});
    expect(moved.ok(), await moved.text()).toBeTruthy();
  }
  const ended = await (await request.get(`/matches/${match}`, {headers: headers(first)})).json();
  expect([ended.status, ended.end_reason]).toEqual(['over', 'finished']);
  return match;
}

test('rate a game after a match, edit the vote and see the public rating on its details page', async ({page, request}, info) => {
  test.setTimeout(240000);
  if (VIEWPORT) await page.setViewportSize({width: VIEWPORT[0], height: VIEWPORT[1]});
  // Readable names, as players would see them (the rows are found by id, so they
  // needn't be unique); one per project, since both projects share the test server.
  const phone = info.project.name === 'mobile';
  const name = phone ? 'Pocket Tic-Tac-Toe' : 'Sunset Tic-Tac-Toe';
  const gameId = await createGame(request, name);
  const player = await createUser(request, phone ? 'Leo' : 'Maya');
  await loginAs(page, player);
  await page.clock.install();
  // In the gallery the puzzle loads independently of the vote and play controls.
  // Keep the same cover and preview layout across all three detail visits.
  await page.goto(`/portal#game=${gameId}`).then(() =>
    expect(page.getByTestId('play-computer').getByRole('button', {name: 'Play against the computer', exact: true})).toBeEnabled())
    .then(() => expectCompactPuzzle(page, '→', 'overview'));

  // Use a repeatable seat and practice seed for the rating journey.
  // The rules sandbox still plays the computer's moves.
  const random = await page.evaluateHandle(() => Math.random);
  await page.evaluate(() => { Math.random = () => 0.125; });
  const card = page.getByTestId('game-vote-card');
  const cells = page.getByTestId('game-stage').getByRole('button', {name: /^Cell \d$/});
  await page.getByTestId('play-computer').getByRole('button', {name: 'Play against the computer', exact: true}).click()
    .then(() => chooseComputerDifficulty(page))
    .then(() => expect(cells.first()).toBeEnabled({timeout: 30000}));
  await random.evaluate(original => { Math.random = original; });
  await random.dispose();
  for (let turn = 0; turn < 9 && !(await card.isVisible()); turn++) {
    const before = await cells.count();
    // Zero available cells also occurs while the computer is thinking.
    await cells.first().click().then(() => expect.poll(async () => {
      if (await card.isVisible()) return true;
      const remaining = await cells.count();
      return remaining > 0 && remaining < before && await cells.first().isEnabled();
    }, {timeout: 30000}).toBe(true)).then(async () => {
      // The prompt can appear while the final mark is still pulsing.
      // A finished board no longer exposes its empty cells as buttons.
      const finished = await card.isVisible();
      const count = finished
        ? await page.getByTestId('game-stage').locator('g[aria-label="X"],g[aria-label="O"]').count()
        : 9 - await cells.count();
      expect(count).toBeGreaterThan(9 - before);
      await expectPaintedMarks(page, count);
    });
  }
  // The card asks once the finished match is saved; it leaves the result and Play again in view.
  await expect(card).toBeInViewport({ratio: 1, timeout: 30000});
  await expect(card).toContainText(`Did you enjoy ${name}?`);
  const playAgain = page.getByRole('button', {name: 'Play again', exact: true}).first();
  await expect(playAgain).toBeInViewport();
  const outcome = page.getByTestId('finished-board-outcome');
  await expect(outcome).toContainText('You lost');
  await expect(outcome).toBeInViewport({ratio: 1});
  await expect(page.getByTestId('finished-match').getByRole('button', {name: 'Share match', exact: true})).toBeInViewport({ratio: 1});
  const [cardBox, buttonBox] = [await card.boundingBox(), await playAgain.boundingBox()];
  expect(cardBox && buttonBox && (cardBox.y >= buttonBox.y + buttonBox.height - 1 || cardBox.y + cardBox.height <= buttonBox.y + 1)).toBeTruthy();
  await page.screenshot({path: info.outputPath('finished-board-rating-prompt.png')});
  await shot(page, 'end-card', info.project.name);
  // Leave request pacing running until the vote saves. Pause inside the
  // 2.5-second acknowledgement, before the gallery's post-click capture.
  await card.getByTestId('game-vote-up').click()
    .then(() => expect(card).toContainText(`Thanks for rating ${name}!`))
    .then(() => page.clock.pauseAt(new Date(Date.now() + 500)));
  try {
    await expect(card).toContainText(`Thanks for rating ${name}!`);
    await expect(card).toBeInViewport({ratio: 1});
    await page.screenshot({path: info.outputPath('finished-board-rating-thanks.png')});
  } finally {
    await page.clock.resume();
  }
  await expect(card).toHaveCount(0, {timeout: 10000});
  await expect(outcome).toBeInViewport({ratio: 1});
  await expect(playAgain).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('finished-board-rating-dismissed.png')});
  const mine = async () => (await request.get(`/games/${gameId}/vote`, {headers: headers(player)})).json();
  expect((await mine()).my_vote).toBe('up');

  // Change the vote on the game's details page: 👎 with a comment.
  const rating = page.getByTestId('game-rating');
  // Wait for this player's saved vote before capturing the returned detail.
  await page.goto(`/portal#game=${gameId}`).then(() => expect(rating).toContainText('You rated this 👍'))
    .then(() => expectCompactPuzzle(page, '→', 'overview'));
  await shot(page, 'details-change', info.project.name);
  await rating.getByTestId('game-vote-change').click();
  await rating.getByTestId('game-vote-down').click();
  const comment = rating.getByTestId('game-vote-comment');
  await comment.scrollIntoViewIfNeeded();
  await expect(comment).toBeInViewport({ratio: 1});
  await comment.fill('The computer is too easy to beat.');
  await expect(rating.getByRole('button', {name: 'Send', exact: true})).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('rating-comment-ready-to-send.png')});
  await shot(page, 'comment-box', info.project.name);
  await rating.getByRole('button', {name: 'Send', exact: true}).click()
    .then(() => expect(rating).toContainText('You rated this 👎'));
  expect(await mine()).toMatchObject({my_vote: 'down', my_comment: 'The computer is too easy to beat.'});

  // The saved vote and its selection ring can look like the earlier thumbs-up
  // states at gallery scale. Keep both before reopening the comment editor.
  await expect(rating.getByTestId('game-vote-change')).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('rating-down-saved.png')});
  await rating.getByTestId('game-vote-change').click();
  await expect(rating.getByTestId('game-vote-down')).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('rating-down-selected.png')});
  await rating.getByTestId('game-vote-down').click();
  await expect(comment).toHaveValue('The computer is too easy to beat.');
  await expect(rating.getByRole('button', {name: 'Remove comment', exact: true})).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('rating-saved-comment.png')});
  await comment.clear();
  await expect(comment).toHaveValue('');
  await expect(rating.getByRole('button', {name: 'Send', exact: true})).toBeDisabled();
  await expect(rating.getByRole('button', {name: 'Remove comment', exact: true})).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('rating-cleared-comment.png')});
  await rating.getByRole('button', {name: 'Skip', exact: true}).click();
  expect(await mine()).toMatchObject({my_vote: 'down', my_comment: 'The computer is too easy to beat.'});
  await rating.getByTestId('game-vote-change').click();
  await rating.getByTestId('game-vote-down').click();
  await rating.getByRole('button', {name: 'Remove comment', exact: true}).click()
    .then(() => expect(rating).toContainText('You rated this 👎'));
  expect(await mine()).toMatchObject({my_vote: 'down', my_comment: ''});

  await rating.getByTestId('game-vote-change').click();
  await rating.getByTestId('game-vote-down').click();
  await expect(comment).toHaveValue('');
  // The editor now has no saved comment. Its control signature can match
  // the first empty editor even though we just removed a persisted comment.
  await expect(rating.getByRole('button', {name: 'Remove comment', exact: true})).toHaveCount(0);
  await comment.scrollIntoViewIfNeeded();
  await expect(comment).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('rating-after-comment-removal.png')});
  await comment.fill('The computer is too easy to beat.');
  await rating.getByRole('button', {name: 'Send', exact: true}).click()
    .then(() => expect(rating).toContainText('You rated this 👎'));

  // Four more players (two finished online matches) bring the game to 5 votes: 2 👍, 3 👎.
  const others = await Promise.all(['Ana', 'Ben', 'Chloe', 'Dev'].map(n => createUser(request, n)));
  const pairs = [[others[0], others[1]], [others[2], others[3]]];
  for (const [first, second] of pairs) {
    const match = await finishOnline(request, gameId, first, second);
    for (const [who, vote] of [[first, 'up'], [second, 'down']] as const) {
      const sent = await request.put(`/games/${gameId}/vote`, {headers: headers(who), data: {vote, match_id: match}});
      expect(sent.ok(), await sent.text()).toBeTruthy();
    }
  }
  // Players now see the rating on the details page.
  const summary = page.getByTestId('game-rating-label');
  await page.reload().then(() => expect(summary).toBeVisible())
    .then(() => expectCompactPuzzle(page, '→', 'overview'));
  await expect(summary).toHaveText('40% 👍 · 5 ratings');
  await expect(summary).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('public-game-rating.png')});
  await shot(page, 'details-rating', info.project.name);
  const leaderboard = page.getByTestId('game-leaderboard');
  await expect(leaderboard.getByText('No ranked players yet.', {exact: true})).toBeVisible();
  await showFully(leaderboard);
  await expect(page.getByTestId('play-community').getByRole('button')).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('rated-game-community-and-leaderboard.png')});
});

test('game cards show the rating once a game has 5 votes, asking for all cards at once', async ({page, request}, info) => {
  test.setTimeout(180000);
  if (VIEWPORT) await page.setViewportSize({width: VIEWPORT[0], height: VIEWPORT[1]});
  const phone = info.project.name === 'mobile';
  const rated = await createGame(request, phone ? 'Harbor Tic-Tac-Toe' : 'Meadow Tic-Tac-Toe');
  const unrated = await createGame(request, phone ? 'Quiet Tic-Tac-Toe' : 'Fresh Tic-Tac-Toe');
  // Six players finish three online matches; five of them vote: 4 👍, 1 👎.
  const players = await Promise.all(['Ana', 'Ben', 'Chloe', 'Dev', 'Eli', 'Fay'].map(n => createUser(request, n)));
  const votes: ['up' | 'down', number][] = [['up', 0], ['up', 1], ['up', 2], ['down', 3], ['up', 4]];
  const matches: string[] = [];
  for (let i = 0; i < 6; i += 2) {
    const match = await finishOnline(request, rated, players[i], players[i + 1]);
    matches.push(match, match);
  }
  for (const [vote, i] of votes) {
    const sent = await request.put(`/games/${rated}/vote`, {headers: headers(players[i]), data: {vote, match_id: matches[i]}});
    expect(sent.ok(), await sent.text()).toBeTruthy();
  }

  // One carousel holding both games, as the catalog would list them.
  const summary = async (id: string) => {
    const game = await (await request.get(`/games/${id}`)).json();
    return {id: game.id, version: game.version, name: game.name, description: game.description,
      cover_url: `/games/${game.id}/versions/${game.version}/cover`,
      allowed_player_counts: game.allowed_player_counts, renderer_type: game.renderer_type};
  };
  const items = [await summary(rated), await summary(unrated)];
  await page.context().route('**/v2/games/carousels', route => route.fulfill({json: [{id: 'miscellaneous', title: 'Miscellaneous'}]}));
  await page.context().route('**/v2/games/carousels/miscellaneous?*', route => route.fulfill({json: {items, next_cursor: null}}));
  const ratingRequests: string[] = [];
  page.on('request', r => { if (new URL(r.url()).pathname === '/games/ratings') ratingRequests.push(r.url()); });
  await loginAs(page, await createUser(request, phone ? 'Leo' : 'Maya'));
  const cover = (index: number) => page.getByRole('img', {name: items[index].name, exact: true});
  const decode = (index: number) => cover(index).locator('xpath=self::img | .//img').first()
    .evaluate((image: HTMLImageElement) => image.decode());
  await stubDailyChallenge(page,'not_played');
  const ratedCard = page.getByRole('link', {name: items[0].name, exact: true});
  const rating = ratedCard.getByTestId('game-card-rating');
  // A decoded cover can appear before its independent ratings request finishes.
  await page.goto('/portal').then(async () => {
    await page.getByRole('heading', {name: 'Miscellaneous', exact: true}).scrollIntoViewIfNeeded({timeout: 30000});
    await expect(ratedCard).toBeVisible({timeout: 30000});
    await ratedCard.scrollIntoViewIfNeeded();
    await decode(0);
    await expect(rating).toHaveText('80% 👍 · 5 ratings');
  });
  await cover(0).scrollIntoViewIfNeeded();
  await expect(cover(0)).toBeInViewport({ratio: 1});
  await expect(rating).toBeInViewport({ratio: 1});
  // A game with fewer than 5 votes shows no rating.
  await expect(page.getByRole('link', {name: items[1].name, exact: true}).getByTestId('game-card-rating')).toHaveCount(0);
  // The unrated card keeps the line empty, so the game details buttons of the row line up.
  await expect(page.getByRole('link', {name: items[1].name, exact: true}).getByTestId('game-card-rating-empty')).toHaveCount(1);
  const plays = page.getByRole('button', {name: /^Game details: /});  // the two cards' buttons
  await expect(plays).toHaveCount(2);
  const [first, second] = [await plays.nth(0).boundingBox(), await plays.nth(1).boundingBox()];
  expect(first && second && Math.abs(first.y - second.y) < 1).toBeTruthy();
  // Both cards were asked for in one request.
  expect(ratingRequests.filter(url => url.includes(rated) && url.includes(unrated))).toHaveLength(1);
  await plays.first().scrollIntoViewIfNeeded();
  await expect(plays.first()).toBeInViewport({ratio: 1});
  const unratedCard = page.getByRole('link', {name: items[1].name, exact: true});
  await unratedCard.scrollIntoViewIfNeeded().then(() => decode(1));
  await cover(1).scrollIntoViewIfNeeded();
  await expect(cover(1)).toBeInViewport({ratio: 1});
  await plays.nth(1).scrollIntoViewIfNeeded();
  await expect(plays.nth(1)).toBeInViewport({ratio: 1});
  await shot(page, 'game-card', info.project.name);
});
