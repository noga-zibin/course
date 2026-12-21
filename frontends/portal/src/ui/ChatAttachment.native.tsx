import {attachmentName} from '../core/attachment-name';
import {DeferredPhoto} from './PagedScrollView';
import React,{useEffect,useMemo,useState} from 'react';
import {Image,Platform,Pressable} from 'react-native';
import {useVideoPlayer,VideoView} from 'expo-video';
import {File,Directory,Paths} from 'expo-file-system';
import {shareAsync} from 'expo-sharing';
import {randomUUID} from 'expo-crypto';
import {requireOptionalNativeModule} from 'expo-modules-core';
import {Button,Dialog,usePendingAction} from './components';
import {ChatPhotoViewer} from './ChatPhotoViewer';
import {useApp} from './context';
import {copyText} from '../platform/i18n';

const nativeViewer=requireOptionalNativeModule<{openChatAttachment?:(uri:string,mime:string)=>Promise<boolean>}>('LegacyPortal');

function Movie({uri}:{uri:string}){
  // Preparing a source before the Android dialog is measured starts the
  // decoder on a temporary surface. Attach the empty player first so the
  // codec delivers its first frame to the visible surface.
  const {run}=useApp();
  const [ready,setReady]=useState(Platform.OS!=='android');
  const player=useVideoPlayer(Platform.OS==='android'?null:uri);
  useEffect(()=>{
    if(!ready)return;
    let closed=false;
    void run(async()=>{
      if(Platform.OS==='android')await player.replaceAsync(uri);
      if(!closed)player.play();
    });
    return ()=>{closed=true;};
  },[ready,player,uri,run]);
  return <VideoView player={player} nativeControls useExoShutter
    onLayout={ready?undefined:({nativeEvent:{layout}})=>{if(layout.width&&layout.height)setReady(true);}} style={{flex:1}}/>;
}
type MediaProps={url:string;kind:string;name:string};
export function ChatAttachment(props:MediaProps){
  const media=<Media {...props}/>;
  return props.kind==='photo'?<DeferredPhoto>{media}</DeferredPhoto>:media;
}
function Media({url,kind,name}:MediaProps){
  const {p,run}=useApp(),account=p.account!;
  const [movie,setMovie]=useState<File|null>(null);
  const [open,setOpen]=useState(false);
  const {pending,perform}=usePendingAction();
  const [openingViewer,setOpeningViewer]=useState(false);
  const loading=pending&&!openingViewer;
  const source=useMemo(()=>({uri:url,headers:{'X-User-Id':account.id,'X-User-Password':account.password}}),[url,account.id,account.password]);
  useEffect(()=>()=>{if(movie?.exists)movie.delete();},[movie]);
  if(kind==='photo')return <>
    <Pressable accessibilityRole="button" accessibilityLabel={copyText('Open photo')} onPress={()=>setOpen(true)} style={{alignSelf:'flex-start',maxWidth:'100%'}}>
      <Image accessibilityLabel={name} source={source} resizeMode="contain" style={{width:240,maxWidth:'100%',height:180}}/>
    </Pressable>
    {open&&<Dialog visible instant fullScreen title={copyText('Photo')} onClose={()=>setOpen(false)}>
      <ChatPhotoViewer source={source} name={name}/>
    </Dialog>}
  </>;
  return <>
    <Button testID={kind==='movie'?'chat-open-video':'chat-open-file'} compact secondary disabled={pending} busy={loading} onPress={()=>void perform(()=>run(async()=>{
      const directory=new Directory(Paths.cache,'chat-attachments');
      directory.create({idempotent:true});
      // External file receivers may still be reading after the share sheet closes.
      // Older versions cached files directly here. Expire those and new
      // download folders, keeping repeated downloads of the same name separate.
      const cutoff=Date.now()-86400000;
      for(const item of directory.list()){
        const modified=item instanceof File?item.modificationTime:item.info().modificationTime;
        if(modified&&modified<cutoff)item.delete();
      }
      // System players and share targets use the last path component as
      // the displayed name. Keep the random ID one level above that name.
      const clean=attachmentName(name);
      const download=directory.createDirectory(randomUUID());
      const file=await File.downloadFileAsync(url,new File(download,clean),{headers:source.headers});
      if(kind==='movie'){setMovie(file);return;}
      try {
        if(Platform.OS==='android'){
          // A translucent viewer can freeze the last frame of the chat.
          // Paint the downloaded filename before opening it, keeping the tap guarded.
          setOpeningViewer(true);
          await new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())));
        }
        if(!await nativeViewer?.openChatAttachment?.(file.uri,file.type||'application/octet-stream')){
          await shareAsync(file.uri);
        }
      } finally {
        setOpeningViewer(false);
      }
    }))}>{loading?'Loading attachment…':kind==='movie'?'Play video':name}</Button>
    {movie&&<Dialog visible instant fullScreen title={copyText('Video')} onClose={()=>setMovie(null)}>
      <Movie uri={movie.uri}/>
    </Dialog>}
  </>;
}
