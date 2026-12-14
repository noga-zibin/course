import React,{useEffect,useState} from 'react';
import {Pressable,View} from 'react-native';
import {Button,Dialog,Notice} from './components';
import {ChatPhotoViewer} from './ChatPhotoViewer';
import {useApp} from './context';
import {copyText} from '../platform/i18n';

export type AttachmentProps={url:string;kind:string;name:string};

export function ChatAttachment({url,kind,name}:AttachmentProps){
  const {p}=useApp();
  const photo=kind==='photo',movie=kind==='movie';
  const [load,setLoad]=useState(photo),[src,setSrc]=useState(''),[error,setError]=useState('');
  const [open,setOpen]=useState(false),[mediaError,setMediaError]=useState('');
  const account=p.account!;
  useEffect(()=>{
    if(!load)return;
    const controller=new AbortController();
    let objectUrl='';
    void (async()=>{
      const res=await fetch(url,{headers:{'X-User-Id':account.id,'X-User-Password':account.password},signal:controller.signal});
      if(!res.ok)throw new Error('Attachment unavailable');
      const blob=await res.blob();
      if(!controller.signal.aborted){objectUrl=URL.createObjectURL(blob);setSrc(objectUrl);}
    })().catch(()=>{
      if(!controller.signal.aborted){setError('Attachment unavailable');setLoad(false);}
    });
    return ()=>{controller.abort();if(objectUrl)URL.revokeObjectURL(objectUrl);};
  },[load,url,account.id,account.password]);
  const close=()=>{setOpen(false);setMediaError('');};
  const show=()=>{setOpen(true);if(!src){setError('');setLoad(true);}};
  if(photo&&src&&!error)return <>
    <Pressable accessibilityRole="button" accessibilityLabel={copyText('Open photo')} onPress={show} style={{alignSelf:'flex-start',maxWidth:'100%'}}>
      <img src={src} alt={name} data-bug-chat-media="" onError={()=>setError('This photo could not be displayed.')}
        style={{display:'block',width:240,maxWidth:'100%',height:180,objectFit:'contain'}}/>
    </Pressable>
    {open&&<Dialog visible instant fullScreen title={copyText('Photo')} onClose={close}>
      <ChatPhotoViewer source={{uri:src}} name={name}/>
    </Dialog>}
  </>;
  if(movie)return <>
    <Button secondary compact onPress={show}>Play video</Button>
    {open&&<Dialog visible instant fullScreen title={copyText('Video')} onClose={close}>
      {src?<video src={src} controls playsInline autoPlay
        aria-label={name} onError={()=>setMediaError('This video could not be played.')}
        style={{width:'100%',height:0,flexGrow:1,objectFit:'contain'}}/>
        :error?<Button compact secondary onPress={show}>Retry attachment</Button>:<Notice busy>Loading attachment…</Notice>}
      {!!(error||mediaError)&&<Notice error>{error||mediaError}</Notice>}
    </Dialog>}
  </>;
  if(src)return <View style={{gap:4}}>{!!error&&<Notice error>{error}</Notice>}
    <a href={src} download={name} style={{color:'white'}}>{copyText('Download')} {name}</a>
  </View>;
  return <View>{!!error&&<Notice error>{error}</Notice>}
    <Button secondary compact disabled={load} onPress={()=>{setError('');setLoad(true);}}>{load?'Loading attachment…':name}</Button>
  </View>;
}
