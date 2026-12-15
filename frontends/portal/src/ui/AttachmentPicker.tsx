import React,{useRef,useState} from 'react';
import {Modal,Platform,Pressable,StyleSheet,View,useWindowDimensions} from 'react-native';
import {getDocumentAsync} from 'expo-document-picker';
import {launchCameraAsync,launchImageLibraryAsync,requestCameraPermissionsAsync,UIImagePickerPreferredAssetRepresentationMode} from 'expo-image-picker';
import type {DraftItem} from '../platform/chat-share-types';
import {copyText} from '../platform/i18n';
import {ChatCamera} from './ChatCamera';
import {Button,colors,usePendingAction} from './components';
import {useApp} from './context';

const sources=['Camera','Photos','Files'] as const;
type Source=(typeof sources)[number];

export function AttachmentPicker({onPick,disabled,photosOnly,action:sharedAction}:{
  onPick:(items:Omit<DraftItem,'id'>[])=>void|Promise<void>;
  disabled?:boolean;
  photosOnly?:boolean;
  action?:ReturnType<typeof usePendingAction>;
}){
  const {run}=useApp();
  const button=useRef<React.ComponentRef<typeof View>>(null);
  const iosSource=useRef<Source|null>(null);
  const [menu,setMenu]=useState<{left:number;top:number}|null>(null);
  const [cameraOpen,setCameraOpen]=useState(false);
  const {width}=useWindowDimensions();
  const localAction=usePendingAction();
  const action=sharedAction??localAction;
  const pick=(source:Source)=>{
    if(source==='Camera'&&Platform.OS==='web'){setCameraOpen(true);return;}
    return action.perform(()=>run(async()=>{
      if(source==='Files'){
        const result=await getDocumentAsync({type:'*/*',multiple:true,copyToCacheDirectory:true,base64:false});
        if(!result.canceled)await onPick(result.assets.map(asset=>({
          name:asset.name,uri:asset.uri,mime:asset.mimeType,file:asset.file,size:asset.size,
        })));
        return;
      }
      if(source==='Camera'&&!(await requestCameraPermissionsAsync()).granted){
        throw new Error(copyText('Allow camera access to take a photo.'));
      }
      const quality=photosOnly?0.8:1;
      const result=source==='Camera'
        ?await launchCameraAsync({mediaTypes:['images'],quality})
        :await launchImageLibraryAsync({
          mediaTypes:photosOnly?['images']:['images','videos'],allowsMultipleSelection:true,quality,
          ...(photosOnly?{preferredAssetRepresentationMode:UIImagePickerPreferredAssetRepresentationMode.Compatible}:{}),
        });
      if(!result.canceled)await onPick(result.assets.map(asset=>({
        uri:asset.uri,name:asset.fileName||asset.file?.name||(asset.type==='video'?'Video':'Photo'),
        mime:asset.mimeType||asset.file?.type,file:asset.file,size:asset.fileSize??asset.file?.size,
      })));
    }));
  };
  return <>
    <View ref={button} collapsable={false}>
      <Button secondary compact label="Add attachment" expanded={!!menu} disabled={disabled||action.pending}
        onPress={()=>button.current?.measureInWindow((x,y)=>setMenu({
          left:Math.max(4,Math.min(x,width-136)),top:y,
        }))}>+</Button>
    </View>
    <Modal visible={!!menu} transparent onRequestClose={()=>setMenu(null)} onDismiss={()=>{
      const source=iosSource.current;
      iosSource.current=null;
      if(source)void pick(source);
    }}>
      {menu&&<View style={{flex:1}}>
        <Pressable style={StyleSheet.absoluteFill} onPress={()=>setMenu(null)}
          accessibilityRole="button" accessibilityLabel={copyText('Close attachment menu')}/>
        <View pointerEvents="box-none" style={{position:'absolute',left:menu.left,top:0,height:menu.top,justifyContent:'flex-end'}}>
          <View style={styles.menu}>
            {sources.map(source=><Button key={source} compact secondary onPress={()=>{
              setMenu(null);
              // Present the iOS picker once the attachment menu has dismissed.
              if(Platform.OS==='ios')iosSource.current=source;
              else return pick(source);
            }}>{source}</Button>)}
          </View>
        </View>
      </View>}
    </Modal>
    {cameraOpen&&<ChatCamera onClose={()=>setCameraOpen(false)} onPhoto={photo=>{
      setCameraOpen(false);
      void action.perform(()=>run(async()=>{await onPick([photo]);}));
    }}/>}
  </>;
}

const styles=StyleSheet.create({
  menu:{width:132,padding:6,gap:4,backgroundColor:colors.background,borderRadius:10,borderWidth:1,borderColor:colors.muted},
});
