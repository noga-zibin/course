const cp = require('node:child_process');
const fs = require('node:fs');
// Timestamps belong to Actions run 50961170441. Recheck the timeline after each reshoot.
const device = process.argv[2];
const shots = {
  iPad: { build: 61, agent: 23, call: 33, checkers: 47, backgammon: 53, friends: 17, menu: 38, four: 69 },
  iPhone: { build: 70, agent: 34, call: 85, checkers: 57, backgammon: 63, friends: 27, menu: 48, four: 78 },
};
if (!Object.hasOwn(shots, device)) throw Error('Choose iPhone or iPad');
fs.mkdirSync('frames', { recursive: true });
for (const [name, at] of Object.entries(shots[device])) {
  cp.execFileSync(process.env.FFMPEG || 'ffmpeg', [
    '-y',
    '-loglevel',
    'error',
    '-threads',
    '2',
    '-i',
    'raw/' + device + '.mov',
    '-filter_threads',
    '1',
    '-vf',
    'fps=5,trim=start=' + at,
    '-frames:v',
    '1',
    '-threads',
    '1',
    'frames/' + device + '-' + name + '.png',
  ]);
}
