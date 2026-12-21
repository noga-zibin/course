import {useCallback, useRef} from 'react';
import type {ComponentRef} from 'react';
import type {LayoutChangeEvent, NativeScrollEvent, NativeSyntheticEvent, ScrollView} from 'react-native';

// A delayed scroll event can already see a taller transcript or a shorter
// viewport. Only moving up should stop following the end.
export function followsEnd(event: NativeScrollEvent, lastOffset: number, following: boolean) {
  const {contentOffset, contentSize, layoutMeasurement} = event;
  if (contentSize.height - layoutMeasurement.height - contentOffset.y <= 32) return true;
  return following && contentOffset.y >= lastOffset;
}

/** Open at the end and keep it visible until the reader scrolls away. */
export function useScrollAtEnd(historyStart=0, loadEarlier?:()=>void) {
  const ref = useRef<ComponentRef<typeof ScrollView>>(null);
  const atEnd = useRef(true);
  const lastOffset = useRef(0);
  const previous=useRef({height:0,historyStart});
  const viewport=useRef(0);
  const requested=useRef(0);
  // A top sentinel can intersect before the initial scroll to the bottom.
  // Use the measured distance from the intended end until the reader moves.
  const preload=useCallback(()=>{
    if(!historyStart||!loadEarlier||requested.current===historyStart)return;
    const {height,historyStart:measuredStart}=previous.current;
    if(!viewport.current||!height||measuredStart!==historyStart)return;
    if((atEnd.current?height-viewport.current:lastOffset.current)>320)return;
    requested.current=historyStart;
    loadEarlier();
  },[historyStart,loadEarlier]);
  const alignEnd = useCallback(() => {
    if (atEnd.current) ref.current?.scrollToEnd({animated: false});
  }, []);
  const onLayout=useCallback(({nativeEvent}:LayoutChangeEvent)=>{
    viewport.current=nativeEvent.layout.height;
    alignEnd();
    preload();
  },[alignEnd,preload]);
  const onScroll = useCallback(({nativeEvent}: NativeSyntheticEvent<NativeScrollEvent>) => {
    atEnd.current = followsEnd(nativeEvent, lastOffset.current, atEnd.current);
    lastOffset.current = nativeEvent.contentOffset.y;
    if(!atEnd.current)preload();
  },[preload]);

  const resized=useCallback((_:number,height:number)=>{
    if(atEnd.current)alignEnd();
    else if(historyStart<previous.current.historyStart){
      lastOffset.current+=height-previous.current.height;
      ref.current?.scrollTo({y:lastOffset.current,animated:false});
    }
    previous.current={height,historyStart};
    preload();
  },[alignEnd,historyStart,preload]);
  return {ref, onLayout, onContentSizeChange: resized, onScroll, scrollEventThrottle: 16};
}
