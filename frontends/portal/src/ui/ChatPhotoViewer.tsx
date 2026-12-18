import {copyText} from '../platform/i18n';
import React,{useState} from 'react';
import {Image,Platform,ScrollView,View,type ImageSourcePropType} from 'react-native';
import {Button,Row} from './components';

const zoomLevels=[1,1.5,2,3,4];

export function ChatPhotoViewer({source,name}:{source:ImageSourcePropType;name:string}){
  const [level,setLevel]=useState(0);
  const [size,setSize]=useState({width:0,height:0});
  const [original,setOriginal]=useState({width:0,height:0});
  const fit=original.width&&original.height?Math.min(size.width/original.width,size.height/original.height):0;
  const zoom=zoomLevels[level];
  const width=fit?Math.round(original.width*fit*zoom):size.width;
  const height=fit?Math.round(original.height*fit*zoom):size.height;
  return <View style={{flex:1,gap:8}}>
    <View style={{flex:1}} onLayout={({nativeEvent:{layout:{width,height}}})=>setSize({width,height})}>
      {size.width>0&&size.height>0&&<ScrollView key={level===0?'fit':'zoom'} nestedScrollEnabled style={{flex:1}}>
        <ScrollView horizontal nestedScrollEnabled contentContainerStyle={{minWidth:size.width,justifyContent:'center',alignItems:'center',minHeight:size.height}}>
          {Platform.OS==='web'&&typeof source==='object'&&'uri' in source
            ? <img src={source.uri} alt={name} data-bug-chat-media=""
                onLoad={({currentTarget:{naturalWidth,naturalHeight}})=>setOriginal({width:naturalWidth,height:naturalHeight})}
                style={{width,height,objectFit:'contain',flexShrink:0,display:'block'}}/>
            : <Image source={source} accessibilityLabel={name} resizeMode="contain" style={{width,height}}
                onLoad={({nativeEvent:{source:{width,height}}})=>setOriginal({width,height})}/>}
        </ScrollView>
      </ScrollView>}
    </View>
    <Row style={{justifyContent:'center'}}>
      <Button compact secondary disabled={level===0} onPress={()=>setLevel(level-1)}>{copyText('Zoom out')}</Button>
      <Button compact secondary disabled={level===zoomLevels.length-1} onPress={()=>setLevel(level+1)}>{copyText('Zoom in')}</Button>
    </Row>
  </View>;
}
