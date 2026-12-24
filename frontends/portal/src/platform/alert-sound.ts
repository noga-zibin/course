import {Asset} from 'expo-asset';
import {getAudioContext,unlockGameSounds} from '../game/gameSound';

let turnBuffer: Promise<AudioBuffer> | undefined;

export function playTurnSound() {
  const audio=getAudioContext();
  if(audio?.state!=='running')return;
  turnBuffer??=fetch(Asset.fromModule(require('./sounds/message.wav')).uri)
    .then(response=>{
      if(!response.ok)throw new Error('Unable to load the turn sound');
      return response.arrayBuffer();
    })
    .then(bytes=>audio.decodeAudioData(bytes))
    .catch(error=>{turnBuffer=undefined;throw error;});
  let cancelled=false;
  let source: AudioBufferSourceNode | undefined;
  void turnBuffer.then(buffer=>{
    if(cancelled||audio.state!=='running'||document.hidden)return;
    source=audio.createBufferSource();
    source.buffer=buffer;
    source.connect(audio.destination);
    source.onended=()=>source?.disconnect();
    source.start();
  }).catch(()=>{});
  return ()=>{
    cancelled=true;
    source?.stop();
  };
}

export function prepareAlertSounds() {
  window.addEventListener('pointerup',unlockGameSounds);
  window.addEventListener('keydown',unlockGameSounds);
  return () => {
    window.removeEventListener('pointerup',unlockGameSounds);
    window.removeEventListener('keydown',unlockGameSounds);
  };
}

export function playAlertSound(kind:'message'|'ring') {
  const audio=getAudioContext();
  const notes=kind==='ring'?[[660,0,.22],[880,.25,.28]]:[[784,0,.12],[1047,.12,.22]];
  const playing=new Set<OscillatorNode>();
  const play=()=>{
    if(audio?.state!=='running')return;
    for(const [frequency,offset,duration] of notes){
      const oscillator=audio.createOscillator(),gain=audio.createGain(),at=audio.currentTime+offset;
      oscillator.frequency.value=frequency;
      gain.gain.setValueAtTime(.0001,at);
      gain.gain.exponentialRampToValueAtTime(.12,at+.012);
      gain.gain.exponentialRampToValueAtTime(.0001,at+duration);
      oscillator.connect(gain);gain.connect(audio.destination);
      playing.add(oscillator);
      oscillator.onended=()=>{playing.delete(oscillator);gain.disconnect();oscillator.disconnect();};
      oscillator.start(at);oscillator.stop(at+duration);
    }
  };
  play();
  const timer=kind==='ring'?setInterval(play,2100):undefined;
  return ()=>{clearInterval(timer);for(const oscillator of playing)oscillator.stop();};
}
