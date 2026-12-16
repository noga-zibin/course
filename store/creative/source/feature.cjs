const { sharp, svg, txt, fs } = require('./helpers.cjs');
const out = require('node:path').resolve(__dirname, '../..') + '/',
  lime = '#c6f432',
  ink = '#10141f',
  lav = '#b9a8ff';
async function create() {
  let pic = fs.readFileSync(out + 'capture/callers.jpg').toString('base64');
  let art =
    '<defs><radialGradient id="halo" cx="74%" cy="50%" r="60%"><stop stop-color="#34336c"/><stop offset="1" stop-color="#111529"/></radialGradient><pattern id="checks" width="160" height="160" patternUnits="userSpaceOnUse" patternTransform="rotate(-11)"><path fill="#9296ff" d="M0 0h80v80H0zM80 80h80v80H80z"/></pattern></defs><rect width="1024" height="500" fill="url(#halo)"/><rect x="495" width="529" height="500" fill="url(#checks)" opacity=".065"/>';
  function tile(x, y, i, rot, c) {
    return (
      '<g transform="translate(' +
      x +
      ' ' +
      y +
      ') rotate(' +
      rot +
      ')"><rect x="-3" y="7" width="178" height="178" rx="37" fill="#101026"/><rect x="-5" y="-5" width="178" height="178" rx="37" fill="' +
      c +
      '"/><clipPath id="pic' +
      i +
      '"><rect width="168" height="168" rx="32"/></clipPath><g clip-path="url(#pic' +
      i +
      ')"><image x="' +
      -168 * i +
      '" width="336" height="168" xlink:href="data:image/jpeg;base64,' +
      pic +
      '"/></g></g>'
    );
  }
  const sparkle = (x, y, size, color) =>
    '<path d="M0 -24Q2 -2 21 0Q2 2 0 24Q-2 2 -21 0Q-2 -2 0 -24Z" transform="translate(' +
    x +
    ' ' +
    y +
    ') scale(' +
    size +
    ')" fill="' +
    color +
    '"/>';
  art += tile(551, 99, 0, -7, lime) + tile(754, 239, 1, 6, lav);
  art +=
    '<g transform="translate(783 73) rotate(8) scale(1.14)"><path d="M8 113h100v13H8zM17 108c0-23 33-30 31-54l-25 16L6 60l13-27 18-13L33 1l23 11C96 14 104 65 97 108Z" fill="#c6f432"/><path d="M65 26Q89 35 88 87M47 46l11-7" fill="none" stroke="#181634" stroke-width="6" stroke-linecap="round"/><circle cx="35" cy="36" r="4" fill="#181634"/></g>';
  art +=
    '<g transform="translate(592 316) rotate(-9)" fill="#bda8ff"><circle cx="55" cy="20" r="28"/><path d="M22 47h66v10H22zM36 63H74Q73 93 100 99H10Q37 93 36 63M6 104h98v11H6Z"/></g>';
  art += sparkle(945, 182, 1.15, lime) + sparkle(543, 348, 0.72, lav) + sparkle(745, 58, 0.6, 'white');
  art +=
    txt('BuildPlay', 31, 93, 130, lav, 'start') +
    txt('Call. Play.', 76, 90, 225, '#fbfaff', 'start') +
    txt('Catch up.', 76, 90, 309, lime, 'start');
  art +=
    '<g transform="translate(98 371)" fill="#c6f432">' +
    [9, 21, 35, 17, 29, 46, 25, 13, 29, 10]
      .map((h, i) => '<rect x="' + i * 10 + '" y="' + -h / 2 + '" width="5" height="' + h + '" rx="2.5"/>')
      .join('') +
    '</g>';
  let source = svg(1024, 500, art)
    .toString()
    .replace('<svg ', '<svg xmlns:xlink="http://www.w3.org/1999/xlink" ');
  fs.writeFileSync(out + 'creative/feature.svg', source);
  await sharp(Buffer.from(source), { density: 216 })
    .resize(1024, 500)
    .removeAlpha()
    .png()
    .toFile(out + 'google-play/feature-graphic.png');
}
create();
