const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {test} = require('node:test');
const vm = require('node:vm');
const callEngineSource = readFileSync(require.resolve('../../static/shared/call-engine.js'), 'utf8');

test('mic and camera choices made before capture apply before a call publishes its stream', async () => {
  let grantMedia;
  const media = new Promise(resolve => { grantMedia = resolve; });
  const sandbox = {
    navigator: {mediaDevices: {getUserMedia: () => media}},
    setTimeout, clearTimeout,
  };
  vm.runInNewContext(callEngineSource, sandbox);
  const audio = {enabled: true, stop() {}};
  const video = {enabled: true, stop() {}};
  const stream = {
    getAudioTracks: () => [audio],
    getVideoTracks: () => [video],
    getTracks: () => [audio, video],
  };
  let session;
  const published = new Promise((resolve, reject) => {
    session = sandbox.BuildPlayCall.start({
      me: 'local',
      video: true,
      muted: true,
      changed: () => resolve([audio.enabled, video.enabled]),
      ended: message => reject(new Error(message)),
      request: async () => ({iceServers: [], peers: [], events: []}),
    });
  });
  try {
    session.camera(false);
    grantMedia(stream);
    assert.deepEqual(await published, [false, false]);
    session.mute(false);
    session.camera(true);
    assert.deepEqual([audio.enabled, video.enabled], [true, true]);
  } finally {
    session.close();
  }
});

test('unsupported video capture ends before joining and provides a recovery action', async () => {
  const requests = [];
  const sandbox = {
    navigator: {mediaDevices: {getUserMedia: async () => {
      throw new DOMException('Not supported', 'NotSupportedError');
    }}},
    setTimeout, clearTimeout,
  };
  vm.runInNewContext(callEngineSource, sandbox);
  const result = await new Promise((resolve, reject) => {
    sandbox.BuildPlayCall.start({
      me: 'local',
      video: true,
      changed: () => reject(new Error('Published media after capture failed')),
      ended: (message, reason) => resolve({message, reason}),
      request: async (method, path) => { requests.push([method, path]); },
    });
  });
  assert.equal(result.reason, 'media_unsupported');
  assert.match(result.message, /camera and microphone.*another browser or on another device/);
  assert.deepEqual(requests, [['DELETE', '']]);
});
