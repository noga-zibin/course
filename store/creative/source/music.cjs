// Original plucked mallets and soft rhythmic clicks. 20 seconds at 96 BPM.
const fs = require('fs'),
  rate = 48000,
  length = 20,
  audio = new Float32Array(length * rate * 2);
function play(start, note, amp, decay, pan, kind = 'key') {
  const f = 440 * Math.pow(2, (note - 69) / 12);
  for (let i = 0; i < rate * decay * 7; i++) {
    const j = Math.round(start * rate) + i,
      t = i / rate,
      x = Math.PI * 2 * f * t;
    if (j >= audio.length / 2) break;
    let y =
      Math.sin(x + 0.5 * Math.sin(x * 2.01) * Math.exp(-18 * t)) +
      0.27 * Math.sin(2 * x) +
      0.12 * Math.sin(x * 4.1);
    if (kind === 'kick') y = Math.sin(313 * t + 8 * (1 - Math.exp(-38 * t)));
    if (kind === 'tick') y = Math.sin(x) + 0.5 * Math.sin(x * 1.52);
    const a = Math.min(t * 630, 1) * Math.exp(-t / decay) * amp * y;
    audio[2 * j] += a * (1 - pan);
    audio[2 * j + 1] += a * (1 + pan);
  }
}
const chords = [
  [50, 57, 61, 64, 66],
  [45, 52, 59, 61, 64],
  [47, 54, 57, 62, 66],
  [43, 50, 57, 59, 62],
];
const tune = [
  [78, 81, 0, 83, 0, 81, 78, 0],
  [76, 0, 0, 73, 76, 0, 0, 0],
  [74, 78, 0, 81, 83, 0, 81, 0],
  [79, 0, 78, 0, 74, 0, 0, 0],
  [78, 0, 81, 0, 83, 85, 0, 81],
  [76, 0, 0, 73, 76, 0, 78, 0],
  [74, 78, 0, 81, 83, 0, 86, 0],
  [83, 0, 81, 0, 74, 0, 0, 0],
];
for (let bar = 0; bar < 8; bar++) {
  const c = chords[bar % 4];
  for (let j = 0; j < 8; j++) {
    const t = 2.5 * bar + 0.3125 * j;
    if (bar === 7 && j > 4) break;
    if (j === 0 || j === 4) {
      play(t, 42, 0.19, 0.078, 0, 'kick');
      play(t, c[0] - 12, 0.13, 0.36, 0.01);
    }
    if ([1, 3, 6].includes(j)) play(t, c[1 + (j % 4)] + 12, 0.06, 0.17, -0.36);
    if (j === 0 || j === 5)
      for (let n = 1; n < 5; n++) play(t + 0.017 * n, c[n], 0.045, 0.31, 0.12 * n - 0.32);
    if (j % 4 === 2) play(t, 85, 0.073, 0.028, 0.16, 'tick');
    if (tune[bar][j]) play(t + 0.012, tune[bar][j], 0.112, 0.19, 0.14);
  }
}
const pcm = Buffer.alloc(audio.length * 2);
audio.forEach((x, i) =>
  pcm.writeInt16LE(
    Math.round(29500 * Math.tanh(x * 1.6) * Math.min(1, (audio.length - i) / (rate * 1.2))),
    2 * i,
  ),
);
fs.writeFileSync('mix.pcm', pcm);
