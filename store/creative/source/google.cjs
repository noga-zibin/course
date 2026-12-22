const { sharp, fs } = require('./helpers.cjs');
const names = ['build', 'agent', 'call', 'checkers', 'backgammon', 'friends', 'menu', 'four'];
async function google() {
  fs.mkdirSync('frames', { recursive: true });
  for (const [device, files, h] of [
    ['phone', [13, 6, 8, 11, 12, 4, 9, 16], 96],
    ['small', [14, 6, 8, 11, 12, 4, 9, 16], 106],
    ['large', [14, 5, 7, 10, 12, 3, 8, 15], 137],
  ]) {
    for (const [i, k] of files.entries()) {
      const src = 'raw/' + device + '-' + k + '.png';
      const m = await sharp(src).metadata();
      const input = await sharp({ create: { width: m.width, height: h, channels: 3, background: '#090e17' } })
        .png()
        .toBuffer();
      await sharp(src)
        .composite([{ input, top: 0, left: 0 }])
        .removeAlpha()
        .png()
        .toFile('frames/' + device + '-' + names[i] + '.png');
    }
  }
}
google();
