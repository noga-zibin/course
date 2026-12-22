const { sharp, svg, txt } = require('./helpers.cjs');
const cp = require('child_process');
const opt = {
  iPhone: [886, 1920, 'apple/iphone-preview.mp4'],
  iPad: [1200, 1600, 'apple/ipad-preview.mp4'],
  phone: [1080, 1920, 'google-play/youtube.mp4'],
};
async function edit(device, clips) {
  const [w, h, target] = opt[device],
    store = require('node:path').resolve(__dirname, '../..') + '/';
  const args = ['-y', '-loglevel', 'error', '-filter_complex_threads', '1'];
  let filter = '',
    tracks = '',
    t = 0,
    i = 0,
    id = 0;
  for (let [clip, at, duration, line, location = 0.8, rate = 1] of clips) {
    const n = duration * 30;
    args.push('-threads', '1', '-i', clip);
    const index = id++;
    filter +=
      '[' +
      index +
      ':v]' +
      'fps=10,trim=start=' +
      at +
      ':duration=' +
      duration * rate +
      ',setpts=(PTS-STARTPTS)/' +
      rate +
      ',fps=30,scale=' +
      w +
      ':' +
      h +
      ':force_original_aspect_ratio=increase:flags=lanczos,crop=' +
      w +
      ':' +
      h +
      ',setsar=1,' +
      (device === 'phone' ? 'drawbox=x=0:y=0:w=iw:h=98:color=0x10141f:t=fill,' : '') +
      'tpad=stop_mode=clone:stop_duration=' +
      duration +
      ',trim=end_frame=' +
      n +
      ',setpts=N/30/TB[v' +
      i +
      '];';
    if (line) {
      const size = Math.round(w * (device === 'iPad' ? 0.042 : 0.051));
      const width = Math.round(w * (device === 'iPad' ? 0.7 : 0.88));
      const height = Math.round(size * 1.85);
      let pill =
        '<rect width="100%" height="100%" rx="35" fill="#10162b" fill-opacity=".95"/>' +
        txt(line, size, width / 2, height / 2 + size * 0.335, '#c6f432');
      const name = device + '-label-' + i + '.png';
      await sharp(svg(width, height, pill))
        .png()
        .toFile(name);
      args.push('-i', name);
      filter +=
        '[v' +
        i +
        '][' +
        id++ +
        ':v]overlay=(W-w)/2:H*' +
        location +
        '-h/2:format=auto,format=yuv420p[a' +
        i +
        '];';
      tracks += '[a' + i + ']';
    } else {
      filter += '[v' + i + ']format=yuv420p[a' + i + '];';
      tracks += '[a' + i + ']';
    }
    t += duration;
    i++;
  }
  if (t !== 20) throw Error(t);
  args.push(
    '-f',
    's16le',
    '-ar',
    '48000',
    '-ac',
    '2',
    '-i',
    'mix.pcm',
    '-filter_complex',
    filter + tracks + 'concat=n=' + clips.length + ':v=1:a=0[out]',
    '-map',
    '[out]',
    '-map',
    id + ':a',
    '-map_metadata',
    '-1',
    '-c:v',
    'libx264',
    '-preset',
    'veryfast',
    '-threads',
    '2',
    '-profile:v',
    'high',
    '-level:v',
    '4.0',
    '-pix_fmt',
    'yuv420p',
    '-g',
    '60',
    '-r',
    '30',
  );
  if (device === 'phone') args.push('-crf', '15');
  else
    args.push(
      '-b:v',
      '10400k',
      '-minrate',
      '10400k',
      '-maxrate',
      '10400k',
      '-bufsize',
      '10400k',
      '-x264-params',
      'nal-hrd=cbr:force-cfr=1',
    );
  args.push(
    '-c:a',
    'aac',
    '-b:a',
    '256k',
    '-ar',
    '48000',
    '-ac',
    '2',
    '-movflags',
    '+faststart',
    '-t',
    '20',
    store + target,
  );
  cp.execFileSync(process.env.FFMPEG || 'ffmpeg', args, { stdio: 'inherit' });
}
module.exports = edit;
