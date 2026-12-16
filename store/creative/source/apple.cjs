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
      'apple/' + device + '.mov',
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
  apple('iPhone', { call: 34.8, checkers: 48.7, four: 71.4, friends: 20, backgammon: 55.9, library: 11 });
if (process.argv[2] === 'iPad')
  apple('iPad', {
    call: 74.6,
    chess: 35.8,
    checkers: 44.3,
    friends: 18.2,
    face: 26.7,
    backgammon: 54,
    library: 9,
  });
