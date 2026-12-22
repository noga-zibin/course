const { sharp, svg, txt, fs } = require('./helpers.cjs');
const kit = require('node:path').resolve(__dirname, '../..') + '/';
const formats = {
  iPhone: ['apple/iphone', 1320, 2868],
  iPad: ['apple/ipad', 2064, 2752],
  phone: ['google-play/phone', 1080, 1920],
  small: ['google-play/tablet-7', 1224, 2176],
  large: ['google-play/tablet-10', 1530, 2720],
};
const themes = {
  agent: ['Ask for a tip', 'as you play', '#a9f5dc', '#122239'],
  menu: ['Your games', 'in one menu', '#c4b6ff', '#18223a'],
  build: ['Build a game', 'with AI in chat', '#c6f432', '#18223a'],
  call: ['Video chat', 'while you play', '#7be0ff', '#18223a'],
  chat: ['Plan game night', 'in the group chat', '#bda8ff', '#15203a'],
  friends: ['Send a game', 'right in chat', '#bda8ff', '#15203a'],
  checkers: ['Your turn.', 'Your pace.', '#ffbc95', '#172135'],
  library: ['Save your', 'favorites', '#7be0ff', '#10203b'],
  backgammon: ['Roll the dice', 'in backgammon', '#ffb9d3', '#172135'],
  practice: ['Learn the rules.', 'Try a match.', '#c6f432', '#162337'],
  chess: ['Play chess', 'with friends', '#a5caff', '#15203a'],
  four: ['One more', 'round?', '#91ebdc', '#122239'],
  face: ['Voice or video?', 'Your call.', '#7be0ff', '#122139'],
  variant: ['Build. Play.', 'Fun.', '#c6f432', '#18223a'],
};
async function render(src, frame, name, output) {
  const [, w, h] = formats[frame];
  const [first, second, base, dark] = themes[name];
  const tablet = ['small', 'large'].includes(frame);
  const pad = frame === 'iPad';
  if (tablet) {
    await sharp(src)
      .resize(w, h, { fit: 'contain', background: '#10141f' })
      .removeAlpha()
      .png()
      .toFile(output);
    return;
  }
  const cap = Math.round(h * (pad ? 0.147 : 0.167)),
    margin = Math.round(w * 0.028),
    maxw = w - 2 * margin;
  const screen = await sharp(src)
    .resize(maxw, h - cap - margin, { fit: 'inside' })
    .removeAlpha()
    .png()
    .toBuffer({ resolveWithObject: true });
  const sw = screen.info.width,
    sh = screen.info.height,
    x = Math.round((w - sw) / 2),
    y = cap,
    r = Math.round(w * 0.037);
  const edge = Math.ceil(w * 0.006);
  const round = svg(sw, sh, '<rect width="' + sw + '" height="' + sh + '" rx="' + r + '"/>');
  const input = await sharp(screen.data)
    .composite([{ input: round, blend: 'dest-in' }])
    .png()
    .toBuffer();
  const star = (cx, cy, sc) =>
    '<g transform="translate(' +
    cx +
    ' ' +
    cy +
    ') scale(' +
    sc +
    ')"><path d="M0 -24 Q3 -3 22 0 Q3 3 0 24 Q-3 3 -22 0 Q-3 -3 0 -24Z" fill="' +
    dark +
    '"/></g>';
  const size = Math.round(Math.min(w * 0.098, cap * 0.318));
  let headline = txt(first, size, w / 2, cap * 0.425, dark) + txt(second, size, w / 2, cap * 0.795, dark);
  let bg = '<rect width="100%" height="100%" fill="' + base + '"/>';
  let s = w / 1080;
  bg +=
    '<g opacity=".095"><g transform="translate(' +
    w +
    ' ' +
    h * 0.8 +
    ') rotate(-13)"><circle r="' +
    w * 0.32 +
    '" stroke="' +
    dark +
    '" stroke-width="' +
    w * 0.026 +
    '" fill="none"/><circle r="' +
    w * 0.24 +
    '" stroke="' +
    dark +
    '" stroke-width="' +
    w * 0.026 +
    '" fill="none"/></g>';
  bg +=
    '<path d="M0 ' +
    cap * 1.4 +
    'L' +
    w * 0.72 +
    ' ' +
    h * 0.4 +
    'L0 ' +
    h * 0.55 +
    'Z" fill="' +
    dark +
    '"/></g>';
  bg +=
    star(w * 0.084, cap * 0.51, s * 1.25) +
    star(w * 0.114, cap * 0.36, s * 0.57) +
    star(w * 0.92, cap * 0.68, s * 0.94);
  bg +=
    headline +
    '<rect x="' +
    (x - edge) +
    '" y="' +
    (y - edge) +
    '" width="' +
    (sw + 2 * edge) +
    '" height="' +
    (sh + 2 * edge) +
    '" rx="' +
    (r + edge) +
    '" fill="' +
    dark +
    '"/>';
  await sharp(svg(w, h, bg))
    .composite([{ input, left: x, top: y }])
    .removeAlpha()
    .png()
    .toFile(output);
}
async function generate(plan) {
  for (const frame in plan) {
    const folder = kit + formats[frame][0];
    fs.mkdirSync(folder, { recursive: true });
    let i = 1;
    for (let [name, src] of plan[frame]) {
      const output =
        name === 'variant'
          ? kit + 'creative/' + frame + '-variant.png'
          : folder + '/0' + i++ + '-' + name + '.png';
      await render(src, frame, name, output);
    }
  }
}
module.exports = { generate, render };
