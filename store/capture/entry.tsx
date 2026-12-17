// Entry point for the isolated store photo shoot. Copied to the runner's portal directory.
import React from 'react';
import { registerRootComponent } from 'expo';
import App from './src/App';
import { portal } from './src/core';
const { assets, covers, boards } = require('./studio.json');
const account = { id: 'maya', display_name: 'Maya', password: '', locale: 'en' };
const room = { id: 'a'.repeat(64), members: { maya: 'Maya', eli: 'Eli' }, title: '' };
const dialogue = [
  ['eli', 'Still up for game night?'],
  ['maya', 'Absolutely. How was the trip?'],
  ['eli', 'I have stories. Call me!'],
  ['maya', 'Chess while we talk?'],
  ['eli', 'Only if I get a rematch.'],
  ['maya', 'Deal.'],
  ['maya', '', 'match'],
  ['eli', 'Ready when you are!'],
];
const items = dialogue.map(([sender, text, kind], i) => ({
  sender,
  text,
  kind: kind || 'text',
  room,
  id: 'line-' + i,
  status: 'read',
  stamp: Date.now() - (dialogue.length - i) * 43000,
  game_name: 'Chess',
  match_event: 'invited',
}));
globalThis.fetch = async (url) => ({
  ok: true,
  text: async () => covers[String(url).split('/').pop()] || '',
  json: async () => ({}),
});
const silent = async () => {};
Object.assign(portal.actions, {
  bootstrap: silent,
  refresh: silent,
  refreshMatch: silent,
  refreshNotifications: silent,
  observeGamesCarousel: () => () => {},
  loadMoreGames: silent,
  matchmakingBracket: silent,
  request: async (_, path) => (path.startsWith('/games/ratings?') ? { ratings: {} } : null),
  messengerRequest: async (method, path) =>
    path.endsWith('/info')
      ? room
      : path.endsWith('/presence')
        ? { online: ['maya', 'eli'] }
        : { items: path.includes('?after=') ? [] : items, room, older: null },
});
const savedGames = ['chess', 'backgammon', 'mancala', 'checkers', 'hex'].map((id) => assets[id]);
const recentGames = ['checkers', 'reversi', 'hex', 'mancala', 'chess'].map((id) => assets[id]);
const base = {
  ready: true,
  network: true,
  baseUrl: 'https://studio.invalid',
  account,
  accounts: [account],
  profile: account,
  messengerAvailable: true,
  savedGames,
  recentGames,
  popularGames: Object.values(assets),
  cursors: { recentGames: null, popularGames: null },
};
// Illustrative conversation only. Never contact a builder or publish a game.
globalThis.demoBuildApi = {
  request: async (_, path) => path.includes('/events?')
    ? {state:'closed', total:0, items:[], build_stage:'ready'}
    : {id:'demo', game_name:'Orbit Race', game_id:'demo', state:'closed',
       text:'Build a race to the moon for two. Let us steal fuel!', created_at:new Date().toISOString(),
       milestones:[{role:'agent', state:'closed', at:new Date().toISOString(),
         text:'Your rockets can now steal fuel when they land on the same space. Want to try a round?'}]},
};
const scenes = [
  'catalog',
  'chat',
  'call',
  'chessCall',
  'chess',
  'checkers',
  'backgammon',
  'build',
  'four',
  'disc_drop',
];
function stage(scene) {
  const id = scene === 'four' ? 'disc_drop' : scene === 'chessCall' ? 'chess' : scene;
  const frames = boards[id],
    detail = scene === 'detail';
  globalThis.demoScreen = scene === 'build' ? 'feedback' : scene === 'chat' ? 'chats' : 'games';
  globalThis.demoRoom = scene === 'chat' ? room.id : '';
  globalThis.demoCall = ['call', 'disc_drop', 'chessCall'].includes(scene)
    ? {
        owner: JSON.stringify([base.baseUrl, account.id]),
        room: room.id,
        id: 'evening',
        participants: 2,
        members: room.members,
        video: true,
      }
    : null;
  portal.patch({
    ...base,
    game: detail ? assets.chess : frames ? assets[id] : null,
    selectedMatch: frames?.[Math.max(0, frames.length - 5)] || null,
    selectedGameId: detail ? assets.chess.id : null,
    selectedGame: detail ? assets.chess : null,
  });
  return frames;
}
stage(scenes[0]);
function Studio() {
  const [position, show] = React.useState(0);
  React.useEffect(() => {
    const timers = [];
    scenes.forEach((scene, index) => {
      timers.push(
        setTimeout(() => {
          const frames = stage(scene);
          show(index);
          if (frames)
            frames.slice(-4).forEach((frame, i) =>
              timers.push(
                setTimeout(
                  () => {
                    portal.patch({ selectedMatch: frame });
                  },
                  2700 + i * 1050,
                ),
              ),
            );
        }, index * 7200),
      );
    });
    return () => timers.forEach(clearTimeout);
  }, []);
  return React.createElement(App, { key: position });
}
registerRootComponent(Studio);
