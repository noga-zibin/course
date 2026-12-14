import React,{useEffect,useRef,useState} from 'react';
import {Button,Dialog,Notice} from './components';
import {copyText} from '../platform/i18n';
import type {ChatCameraProps} from './ChatCamera';

export function ChatCamera({onClose,onPhoto}:ChatCameraProps){
  const video=useRef<HTMLVideoElement>(null);
  const [ready,setReady]=useState(false),[error,setError]=useState(false);
  useEffect(()=>{
    let closed=false,stream:MediaStream|undefined;
    void (async()=>{
      stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'}},audio:false});
      if(closed)stream.getTracks().forEach(track=>track.stop());
      else if(video.current){
        video.current.srcObject=stream;
        await video.current.play();
      }
    })().catch(()=>{if(!closed)setError(true);});
    return ()=>{closed=true;stream?.getTracks().forEach(track=>track.stop());};
  },[]);
  return <Dialog visible instant fullScreen title={copyText('Camera')} onClose={onClose}>
    <video ref={video} muted playsInline onPlaying={()=>setReady(true)}
      style={{width:'100%',height:0,flexGrow:1,objectFit:'contain'}}/>
    {error&&<Notice error>Could not use the camera. Check your browser camera permissions.</Notice>}
    <Button disabled={!ready||error} onPress={()=>new Promise<void>(resolve=>{
      const source=video.current;
      if(!source?.videoWidth){resolve();return;}
      const canvas=document.createElement('canvas');
      canvas.width=source.videoWidth;
      canvas.height=source.videoHeight;
      const context=canvas.getContext('2d');
      if(!context){setError(true);resolve();return;}
      context.drawImage(source,0,0);
      canvas.toBlob(blob=>{
        if(video.current){
          if(blob){
            const file=new File([blob],'Camera photo.jpg',{type:'image/jpeg'});
            onPhoto({file,name:file.name,mime:file.type,size:file.size});
          }else setError(true);
        }
        resolve();
      },'image/jpeg',0.92);
    })}>Take photo</Button>
  </Dialog>;
}
