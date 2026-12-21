import {DeferredPhoto} from './PagedScrollView';
import React,{useEffect,useState} from 'react';
import {Pressable} from 'react-native';
import {Button,Dialog,Notice} from './components';
import {ChatPhotoViewer} from './ChatPhotoViewer';
import {useApp} from './context';
import {copyText} from '../platform/i18n';

type Attachment = {src:string;format:'pdf'|'audio'|'text'|'other';text?:string};

type MediaProps={url:string;kind:string;name:string};
export function ChatAttachment(props:MediaProps){
  const media=<Media {...props}/>;
  return props.kind==='photo'?<DeferredPhoto>{media}</DeferredPhoto>:media;
}
function Media({url,kind,name}:MediaProps){
  const {p}=useApp(),account=p.account!;
  const photo=kind==='photo',movie=kind==='movie';
  const [load,setLoad]=useState(photo),[attachment,setAttachment]=useState<Attachment|null>(null);
  const [open,setOpen]=useState(false),[error,setError]=useState(''),[mediaError,setMediaError]=useState('');
  const src=attachment?.src;
  useEffect(()=>{
    if(!load)return;
    const controller=new AbortController();
    let objectUrl='';
    void (async()=>{
      const res=await fetch(url,{headers:{'X-User-Id':account.id,'X-User-Password':account.password},signal:controller.signal});
      if(!res.ok)throw new Error('Attachment unavailable');
      let blob=await res.blob();
      let format:Attachment['format']='other',text:string|undefined;
      if(kind==='file'){
        if((blob.type==='application/pdf'||/\.pdf$/i.test(name))&&await blob.slice(0,5).text()==='%PDF-'){
          format='pdf';
          if(blob.type!=='application/pdf')blob=new Blob([blob],{type:'application/pdf'});
        }else if(blob.type.startsWith('audio/')){
          format='audio';
        }else if((['text/plain','text/csv'].includes(blob.type)||/\.(txt|csv)$/i.test(name))&&blob.size<=1024*1024){
          format='text';
          text=await blob.text();
        }
      }
      if(controller.signal.aborted)return;
      objectUrl=URL.createObjectURL(blob);
      setAttachment({src:objectUrl,format,text});
    })().catch(()=>{
      if(!controller.signal.aborted){setError(copyText('Attachment unavailable'));setLoad(false);}
    });
    return ()=>{controller.abort();if(objectUrl)URL.revokeObjectURL(objectUrl);};
  },[load,url,account.id,account.password,kind,name]);
  const show=()=>{setOpen(true);if(!src){setError('');setLoad(true);}};
  return <>
    {photo&&src&&!mediaError?
      <Pressable accessibilityRole="button" accessibilityLabel={copyText('Open photo')} onPress={show}
        style={{alignSelf:'flex-start',maxWidth:'100%'}}>
        <img src={src} alt={name} data-bug-chat-media="" onError={()=>setMediaError(copyText('This photo could not be displayed.'))}
          style={{display:'block',width:240,maxWidth:'100%',height:180,objectFit:'contain'}}/>
      </Pressable>:
      <Button secondary compact onPress={show}>{photo?copyText('Open photo'):movie?copyText('Play video'):name}</Button>}
    {open&&<Dialog visible instant fullScreen title={photo?copyText('Photo'):movie?copyText('Video'):name} onClose={()=>setOpen(false)}>
      {src&&attachment?<>
        {photo&&!mediaError&&<ChatPhotoViewer source={{uri:src}} name={name}/>}
        {movie&&!mediaError&&<video src={src} controls playsInline autoPlay aria-label={name}
          onError={()=>setMediaError(copyText('This video could not be played.'))}
          style={{width:'100%',height:0,flexGrow:1,objectFit:'contain'}}/>}
        {attachment.format==='audio'&&<audio src={src} controls aria-label={name}
          onError={()=>setMediaError(copyText('This audio could not be played.'))}/>}
        {attachment.format==='text'&&<pre style={{color:'white',whiteSpace:'pre-wrap',overflowWrap:'anywhere',overflow:'auto'}}>{attachment.text}</pre>}
        {!!mediaError&&<Notice error>{mediaError}</Notice>}
        {kind==='file'&&(attachment.format==='other'||(attachment.format==='pdf'&&navigator.pdfViewerEnabled===false))&&<Notice>{copyText('Download this file to open it on your device.')}</Notice>}
        {(kind==='file'||mediaError)&&<a href={src} download={name} style={{color:'white'}}>{copyText('Download')} {name}</a>}
        {/* Keep Download beside the filename even if the browser paints an empty PDF frame. */}
        {attachment.format==='pdf'&&<iframe src={src} title={name} style={{width:'100%',height:0,flexGrow:1,border:0}}/>}
      </>:error?<><Notice error>{error}</Notice><Button compact secondary onPress={show}>{copyText('Retry attachment')}</Button></>:
        <Notice busy>{copyText('Loading attachment…')}</Notice>}
    </Dialog>}
  </>;
}
