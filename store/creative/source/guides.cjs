const { sharp, svg, txt, fs } = require('./helpers.cjs'),
  cp = require('child_process');
(async () => {
  for (let apple of [true, false]) {
    let platform = apple ? 'App Store' : 'Google Play',
      d = apple ? 'iPhone' : 'phone',
      file = apple ? 'apple' : 'play';
    const plan = [
      [
        'store/capture/login',
        'Use two devices',
        'On the first, open More options.',
        'On the second, choose Play as guest.',
      ],
      [
        'store/capture/email',
        'Sign in with Email',
        'Use the private ' + platform + ' address.',
        'Log in appears after you enter it.',
        'No password or inbox is needed.',
      ],
      [
        'menu',
        'Open the menu',
        'Games, Build, Matches and Chats',
        'are at the top. Find Calls in Chats.',
        'Use a guest to try account deletion.',
      ],
      ['checkers', 'Pick a game', 'Open Games. Tap What should we play?', 'or search for Checkers.'],
      [
        'agent',
        'Ask for a tip',
        'Check the OpenAI prompt if shown.',
        'Ask for a game for two, then a rule.',
        'Try a hint in a practice game.',
      ],
      [
        'four',
        'Try the board',
        'Start a practice match.',
        'Use the history controls to see',
        'how the position changed.',
      ],
      [
        'friends',
        'Invite your guest',
        'Create a free invite. Share its link',
        'with the second device. Join there.',
        'Open the conversation in Chats.',
      ],
      [
        'call',
        'Play on a call',
        'Tap the camera. Accept on device two.',
        'Choose Play a game during the call.',
        'Drag the tiles, then end the call.',
      ],
      [
        'build',
        'Explore Build',
        'Describe a game and give it a name.',
        'Ask for one question before building.',
        'Check consent. Reopen the thread.',
      ],
      [
        'menu',
        'Check safety controls',
        'Open a chat and tap the name for',
        'Report abuse and Block. Use Account',
        'to review your AI sharing choices.',
      ],
    ];
    let list = '';
    for (let [i, [src, title, ...lines]] of plan.entries()) {
      let shot = await sharp(i < 2 ? src + '.png' : 'frames/' + d + '-' + src + '.png')
        .resize(330, 666, { fit: 'inside' })
        .png()
        .toBuffer({ resolveWithObject: true });
      let body =
        '<rect width="1280" height="720" fill="#0b1122"/><rect x="810" width="470" height="720" fill="#1a2442"/>' +
        txt('BuildPlay   /   ' + platform + ' review', 28, 58, 82, '#bfafff', 'start') +
        txt(title, 55, 58, 236, '#c6f432', 'start') +
        lines.map((l, k) => txt(l, 34, 58, 323 + 55 * k, '#f6f7ff', 'start')).join('') +
        txt(
          i < 2
            ? 'Website sign-in   •   Private fields omitted'
            : 'Native demo   •   Sample data and simulated calls',
          23,
          58,
          628,
          '#acbbdb',
          'start',
        ) +
        '<rect x="58" y="660" width="670" height="6" fill="#303c55"/><rect x="58" y="660" width="' +
        67 * (i + 1) +
        '" height="6" fill="#b7f235"/>';
      await sharp(svg(1280, 720, body))
        .composite([
          {
            input: shot.data,
            left: 1045 - Math.round(shot.info.width / 2),
            top: 360 - Math.round(shot.info.height / 2),
          },
        ])
        .removeAlpha()
        .png()
        .toFile('guide' + i + '.png');
      list += 'file guide' + i + '.png\nduration 5\n';
    }
    fs.writeFileSync('guide.list', list + 'file guide9.png\n');
    cp.execFileSync(process.env.FFMPEG, [
      '-v',
      'error',
      '-y',
      '-threads',
      '1',
      '-f',
      'concat',
      '-i',
      'guide.list',
      '-vf',
      'fps=24,format=yuv420p',
      '-c:v',
      'libx264',
      '-threads',
      '2',
      '-preset',
      'veryfast',
      '-crf',
      '17',
      '-movflags',
      '+faststart',
      'store/review/' + file + '-guide.mp4',
    ]);
  }
})();
