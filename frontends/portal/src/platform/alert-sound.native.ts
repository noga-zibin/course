import {createVideoPlayer} from 'expo-video';

export function prepareAlertSounds() { return () => {}; }

export function playTurnSound() {
  return playAlertSound('message');
}

export function playAlertSound(kind:'message'|'ring') {
  const player=createVideoPlayer(kind==='ring'?require('./sounds/ring.wav'):require('./sounds/message.wav'));
  player.loop=kind==='ring';
  player.audioMixingMode='mixWithOthers';
  player.play();
  return () => player.release();
}
