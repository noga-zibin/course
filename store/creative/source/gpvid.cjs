const movie = require('./movie.cjs');
const f = 'raw/phone.mp4';
movie('phone', [
  [f, 59.5, 3.5, 'Build a game with AI', 0.65],
  [f, 23.5, 4, 'Ask for a tip', 0.11],
  [f, 67, 3.5, 'Try it on the board', 0.2],
  [f, 39.1, 2, 'Find your games', 0.79],
  [f, 17.6, 2.5, 'Invite a friend', 0.21],
  [f, 34.2, 4.5, 'Talk while you play', 0.873, 0.45],
]);
