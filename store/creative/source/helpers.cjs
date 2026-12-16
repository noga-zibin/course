const sharp = require('sharp'),
  fontkit = require('fontkit'),
  fs = require('fs');
sharp.concurrency(1);
const font = fontkit.openSync(
  require.resolve('@fontsource/plus-jakarta-sans/files/plus-jakarta-sans-latin-800-normal.woff'),
);
function txt(str, size, x, y, color = '#fff', anchor = 'middle', spacing = -0.04) {
  const run = font.layout(str),
    scale = size / font.unitsPerEm;
  const width = run.advanceWidth * scale + (run.glyphs.length - 1) * size * spacing;
  let l = anchor === 'middle' ? -width / 2 : anchor === 'end' ? -width : 0;
  let shapes = '';
  for (let i = 0; i < run.glyphs.length; i++) {
    const p = run.positions[i],
      g = run.glyphs[i];
    shapes +=
      '<path transform="translate(' +
      (l / scale + p.xOffset) +
      ' ' +
      p.yOffset +
      ')" d="' +
      g.path.toSVG() +
      '"/>';
    l += p.xAdvance * scale + size * spacing;
  }
  return (
    '<g fill="' +
    color +
    '" transform="translate(' +
    x +
    ' ' +
    y +
    ') scale(' +
    scale +
    ' ' +
    -scale +
    ')">' +
    shapes +
    '</g>'
  );
}
function svg(w, h, body) {
  return Buffer.from(
    '<svg xmlns="http://www.w3.org/2000/svg" width="' +
      w +
      '" height="' +
      h +
      '" viewBox="0 0 ' +
      w +
      ' ' +
      h +
      '">' +
      body +
      '</svg>',
  );
}
module.exports = { txt, svg, sharp, fs };
