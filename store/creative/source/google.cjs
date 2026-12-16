const { generate } = require('./design.cjs');
const { sharp, fs } = require('./helpers.cjs');
async function google() {
  const plan = {};
  fs.mkdirSync('clean', { recursive: true });
  for (const [device, files, h] of [
    ['phone', [13, 7, 10, 16, 4, 6, 12, 2], 96],
    ['small', [13, 7, 10, 16, 3, 5, 12, 2], 106],
    ['large', [13, 6, 10, 16, 3, 5, 12, 1], 137],
  ]) {
    plan[device] = [];
    for (let [i, k] of files.entries()) {
      const src = (i === 0 ? 'builder/' : 'android/') + device + '-' + k + '.png',
        dest = 'clean/' + device + '-' + k + '.png';
      const m = await sharp(src).metadata();
      // Clear emulator notification icons while preserving the app viewport.
      const input = await sharp(src)
        .extract({ left: 0, top: 0, width: m.width, height: 1 })
        .resize(m.width, h, { fit: 'fill' })
        .png()
        .toBuffer();
      await sharp(src)
        .composite([{ input, top: 0, left: 0 }])
        .removeAlpha()
        .png()
        .toFile(dest);
      plan[device].push([['build', 'call', 'checkers', 'four', 'friends', 'face', 'backgammon', 'library'][i], dest]);
    }
  }
  plan.phone.push(['variant', plan.phone[0][1]]);
  await generate(plan);
}
google();
