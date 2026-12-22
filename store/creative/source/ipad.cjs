const movie = require('./movie.cjs');
const f = 'raw/iPad.mov';
movie('iPad', [
  [f, 60, 3.5, 'Build a game with AI', 0.52, 0.55],
  [f, 21, 4, 'Ask for a tip', 0.175],
  [f, 65, 3.5],
  [f, 36, 2, 'Find your games', 0.78],
  [f, 15, 2.5, 'Invite a friend', 0.24],
  [f, 31.2, 4.5, 'Talk while you play', 0.085, 0.46],
]);
