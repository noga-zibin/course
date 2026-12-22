import React,{useEffect,useState} from 'react';
import {Platform} from 'react-native';
import {useVideoPlayer,VideoView} from 'expo-video';
import {copyText} from '../platform/i18n';
import {Dialog} from './components';
import {useApp} from './context';

export function ChatVideoDialog({uri,onClose}:{uri:string;onClose:()=>void}){
  const {run}=useApp();
  const android=Platform.OS==='android';
  const [shown,setShown]=useState(false);
  const [measured,setMeasured]=useState(false);
  const player=useVideoPlayer(android?null:uri);
  // Android can report a nonzero layout before the dialog window attaches.
  // Preparing the decoder then sends video to a temporary surface and can
  // leave a black frame under working controls for the entire clip.
  const ready=!android||(shown&&measured);
  useEffect(()=>{
    if(!ready)return;
    let closed=false;
    const start=()=>void run(async()=>{
      if(android)await player.replaceAsync(uri);
      if(!closed)player.play();
    });
    // Let the attached window draw its SurfaceView before loading the source.
    let frame:number|undefined;
    if(android)frame=requestAnimationFrame(()=>{frame=requestAnimationFrame(start);});
    else start();
    return ()=>{
      closed=true;
      if(frame!==undefined)cancelAnimationFrame(frame);
    };
  },[android,ready,player,uri,run]);
  return <Dialog visible instant fullScreen title={copyText('Video')} onClose={onClose}
    onShow={android?()=>setShown(true):undefined}>
    <VideoView player={player} nativeControls useExoShutter style={{flex:1}}
      onLayout={android&&!measured?({nativeEvent:{layout}})=>{
        if(layout.width>0&&layout.height>0)setMeasured(true);
      }:undefined}/>
  </Dialog>;
}
