// Entry point for the isolated store photo shoot. Copied to the runner's portal directory.
import React from 'react';
import { registerRootComponent } from 'expo';
import App from './src/App';
import { portal } from './src/core';
const { assets, covers, boards, shots, sceneMs } = require('./studio.json');
const { scenes } = shots;
const featured = assets[scenes.find((scene) => scene.board).board];
const account = { id: 'maya', display_name: 'Maya', password: '', locale: 'en' };
const room = { id: 'a'.repeat(64), members: { maya: 'Maya', eli: 'Eli' }, title: '' };
const dialogue = [
  ['eli', 'Still up for game night?'],
  ['maya', 'Absolutely. How was the trip?'],
  ['eli', 'I have stories. Call me!'],
  ['maya', `${featured.name} while we talk?`],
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
  game_name: featured.name,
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
    path === '/personal-agent'
      ? {busy:false, version:'demo', action:null, history:[
          {role:'user', text:'Just two of us. Something quick?', stamp:Date.now()-95000},
          {role:'assistant', text:'Try Four in a Row. Drop a disc each turn. Line up four across, down or diagonally to win.', stamp:Date.now()-90000},
          {role:'user', text:'Any tips for my first game?', stamp:Date.now()-50000},
          {role:'assistant', text:'Start in the middle. It gives you more ways to make four. Before each move, look for three of theirs you need to block.', stamp:Date.now()-45000, report_ref:'a'.repeat(64)},
        ]}
      : path.endsWith('/info')
      ? room
      : path.endsWith('/presence')
        ? { online: ['maya', 'eli'] }
        : { items: path.includes('?after=') ? [] : items, room, older: null },
});
const savedGames = shots.saved.map((id) => assets[id]);
const recentGames = shots.recent.map((id) => assets[id]);
const base = {
  ready: true,
  network: true,
  baseUrl: 'https://studio.invalid',
  account,
  accounts: [account],
  profile: account,
  personalAgent: true,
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
function stage({screen, board, call, agent, menu}) {
  globalThis.demoAgent = !!agent;
  globalThis.demoMenu = !!menu;
  const frames = boards[board];
  globalThis.demoScreen = screen;
  globalThis.demoRoom = screen === 'chats' ? room.id : '';
  globalThis.demoCall = call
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
    game: frames ? assets[board] : null,
    selectedMatch: frames?.[Math.max(0, frames.length - 5)] || null,
    selectedGameId: null,
    selectedGame: null,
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
        }, index * sceneMs),
      );
    });
    return () => timers.forEach(clearTimeout);
  }, []);
  return React.createElement(App, { key: position });
}
registerRootComponent(Studio);
