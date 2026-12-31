import React, {useState} from 'react';
import {View, type LayoutChangeEvent, type NativeScrollEvent, type NativeSyntheticEvent} from 'react-native';
import {useNearViewport} from './PagedScrollView';

const width=300;
const gap=14;
const stride=width+gap;

export const carouselCard={width,flexShrink:0,padding:16};
export const carouselProps={
  horizontal:true,
  keyboardShouldPersistTaps:'handled',
  contentContainerStyle:{paddingBottom:6},
  initialNumToRender:3,
  windowSize:3,
  maxToRenderPerBatch:4,
  getItemLayout:(_:unknown,index:number)=>({index,length:width,offset:index*stride}),
  ItemSeparatorComponent:()=> <View style={{width:gap}}/>,
} as const;

// Fetch another page only when this row is near the screen and the user
// is within about one card of the end, including short rows on wide screens.
export function useCarouselViewport(count:number) {
  const {anchor,near}=useNearViewport();
  const [viewport,setViewport]=useState(0),[offset,setOffset]=useState(0);
  const visible=near&&viewport>0;
  return {
    anchor,visible,
    approachingEnd:visible&&offset+viewport+400>=stride*count,
    first:Math.floor(offset/stride),
    end:Math.ceil((offset+viewport)/stride),
    scrollProps:{
      scrollEventThrottle:32,
      onLayout:(event:LayoutChangeEvent)=>setViewport(event.nativeEvent.layout.width),
      onScroll:(event:NativeSyntheticEvent<NativeScrollEvent>)=>setOffset(Math.abs(event.nativeEvent.contentOffset.x)),
    },
  };
}
