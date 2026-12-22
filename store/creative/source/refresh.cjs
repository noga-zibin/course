const { generate } = require('./design.cjs');
const names = ['build', 'agent', 'call', 'checkers', 'backgammon', 'friends', 'menu', 'four'];
const plan = {};
for (const device of process.argv.slice(2)) {
  plan[device] = names.map((name) => [name, 'frames/' + device + '-' + name + '.png']);
  if (['iPhone', 'phone'].includes(device)) plan[device].push(['variant', plan[device][0][1]]);
}
generate(plan);
