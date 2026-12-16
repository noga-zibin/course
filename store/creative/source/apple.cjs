const cp = require('child_process');
const { generate } = require('./design.cjs');
async function apple(device, shots) {
  const plan = [];
  for (const [name, at] of Object.entries(shots)) {
    const dest = device + '-' + name + '.png';
    cp.execFileSync(process.env.FFMPEG || 'ffmpeg', [
      '-y',
      '-loglevel',
      'error',
      '-threads',
      '1',
      '-i',
      (name === 'build' ? 'builder/' : 'apple/') + device + '.mov',
      '-vf',
      'fps=10,trim=start=' + at,
      '-frames:v',
      '1',
      dest,
    ]);
    plan.push([name, dest]);
  }
  if (device === 'iPhone') plan.push(['variant', plan[0][1]]);
  await generate({ [device]: plan });
}
if (process.argv[2] === 'iPhone')
  apple('iPhone', { build: 63, call: 36.6, checkers: 51.1, four: 69.4, friends: 22, backgammon: 59, library: 14 });
if (process.argv[2] === 'iPad')
  apple('iPad', {
    build: 60,
    call: 74.6,
    chess: 37.8,
    checkers: 44.3,
    friends: 18.2,
    face: 25.5,
    backgammon: 54,
    library: 9,
  });
