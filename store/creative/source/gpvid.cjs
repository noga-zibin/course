const m = require('./movie.cjs');
const f = 'android/phone.mp4';
m('phone', [
  ['builder/phone.mp4', 58, 4, 'Build a game with AI', 0.732],
  [f, 16.8, 2.5, 'Invite a friend', 0.19],
  [f, 31.3, 3.5, 'Talk while you play', 0.874, 0.9],
  [f, 25.6, 2, 'Start a video call', 0.244],
  [f, 45.5, 3, 'Take turns', 0.241],
  [f, 67, 3],
  [f, 32.3, 2, 'Build. Play. Fun.', 0.874],
]);
