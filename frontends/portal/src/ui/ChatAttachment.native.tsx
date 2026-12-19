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
  const player=useVideoPlayer(uri,player=>player.play());
  // Keep Android video in the same composited view as the modal. A
  // separate SurfaceView can leave a black rectangle under the controls.
  return <VideoView player={player} nativeControls style={{flex:1}}
    surfaceType={Platform.OS==='android'?'textureView':undefined}/>;
}
export function ChatAttachment({url,kind,name}:{url:string;kind:string;name:string}){
  const {p,run}=useApp(),account=p.account!;
  const [movie,setMovie]=useState<File|null>(null);
  const [open,setOpen]=useState(false);
  const {pending,perform}=usePendingAction();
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
    <Button testID={kind==='movie'?'chat-open-video':'chat-open-file'} compact secondary disabled={pending} onPress={()=>perform(()=>run(async()=>{
      const directory=new Directory(Paths.cache,'chat-attachments');
      directory.create({idempotent:true});
      // External file receivers may still be reading after the share sheet closes.
      for(const item of directory.list())if(item instanceof File && item.modificationTime && item.modificationTime<Date.now()-86400000)item.delete();
      const clean=name.replace(/[^\w. -]/g,'_').replace(/^\.+/,'')||'Attachment';
      const file=await File.downloadFileAsync(url,new File(directory,randomUUID()+'-'+clean),{headers:source.headers});
      if(kind==='movie')setMovie(file);
      else if(!await nativeViewer?.openChatAttachment?.(file.uri,file.type||'application/octet-stream')){
        await shareAsync(file.uri);
      }
    }))}>{pending?'Loading attachment…':kind==='movie'?'Play video':name}</Button>
    {movie&&<Dialog visible instant fullScreen title={copyText('Video')} onClose={()=>setMovie(null)}>
      <Movie uri={movie.uri}/>
    </Dialog>}
  </>;
}
