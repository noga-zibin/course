import React,{useEffect,useRef,useState} from 'react';
import {Button,Dialog,Notice,Row} from './components';
import {copyText} from '../platform/i18n';
import type {ChatCameraProps} from './ChatCamera';

type FacingMode = 'user' | 'environment';

export function ChatCamera({onClose,onPhoto}:ChatCameraProps){
  const video=useRef<HTMLVideoElement>(null);
  const [ready,setReady]=useState(false),[error,setError]=useState(false);
  const [facing,setFacing]=useState<FacingMode>('environment');
  const [switchRequest,setSwitchRequest]=useState<{from:FacingMode;to:FacingMode}>();
  const [switchFailed,setSwitchFailed]=useState(false);
  useEffect(()=>{
    let closed=false,stream:MediaStream|undefined,preview:HTMLVideoElement|null=null;
    void (async()=>{
      let preferred:FacingMode=switchRequest?.to??'environment';
      try{
        stream=await navigator.mediaDevices.getUserMedia({
          video:{facingMode:switchRequest?{exact:preferred}:{ideal:preferred}},
          audio:false,
        });
      }catch(error){
        if(closed)return;
        if(!switchRequest)throw error;
        setSwitchFailed(true);
        preferred=switchRequest.from;
        stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:preferred}},audio:false});
      }
      preview=video.current;
      if(closed||!preview){
        stream.getTracks().forEach(track=>track.stop());
        return;
      }
      const actual=stream.getVideoTracks()[0]?.getSettings().facingMode;
      setFacing(actual==='user'||actual==='environment'?actual:preferred);
      preview.srcObject=stream;
      await preview.play();
      if(!closed)setReady(true);
    })().catch(()=>{
      if(closed)return;
      stream?.getTracks().forEach(track=>track.stop());
      if(preview)preview.srcObject=null;
      setError(true);
    });
    return ()=>{
      closed=true;
      stream?.getTracks().forEach(track=>track.stop());
      if(preview)preview.srcObject=null;
    };
  },[switchRequest]);
  return <Dialog visible instant fullScreen title={copyText('Camera')} onClose={onClose}>
    <video ref={video} muted playsInline
      style={{width:'100%',height:0,flexGrow:1,objectFit:'contain'}}/>
    {error&&<Notice error>Could not use the camera. Check your browser camera permissions.</Notice>}
    {!error&&switchFailed&&<Notice error>{copyText('Could not switch cameras.')}</Notice>}
    <Row>
      <Button secondary disabled={!ready||error} onPress={()=>{
        setReady(false);
        setSwitchFailed(false);
        setSwitchRequest({from:facing,to:facing==='environment'?'user':'environment'});
      }}>{copyText('Switch camera')}</Button>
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
      })}>{copyText('Take photo')}</Button>
    </Row>
  </Dialog>;
}
