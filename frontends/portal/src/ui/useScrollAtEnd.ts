import {useCallback, useRef} from 'react';
import type {ComponentRef} from 'react';
import type {NativeScrollEvent, NativeSyntheticEvent, ScrollView} from 'react-native';

// A delayed scroll event can already see a taller transcript or a shorter
// viewport. Only moving up should stop following the end.
export function followsEnd(event: NativeScrollEvent, lastOffset: number, following: boolean) {
  const {contentOffset, contentSize, layoutMeasurement} = event;
  if (contentSize.height - layoutMeasurement.height - contentOffset.y <= 32) return true;
  return following && contentOffset.y >= lastOffset;
}

/** Open at the end and keep it visible until the reader scrolls away. */
export function useScrollAtEnd(historyStart=0) {
  const ref = useRef<ComponentRef<typeof ScrollView>>(null);
  const atEnd = useRef(true);
  const lastOffset = useRef(0);
  const alignEnd = useCallback(() => {
    if (atEnd.current) ref.current?.scrollToEnd({animated: false});
  }, []);
  const onScroll = useCallback(({nativeEvent}: NativeSyntheticEvent<NativeScrollEvent>) => {
    atEnd.current = followsEnd(nativeEvent, lastOffset.current, atEnd.current);
    lastOffset.current = nativeEvent.contentOffset.y;
  }, []);

  const previous=useRef({height:0,historyStart});
  const resized=useCallback((_:number,height:number)=>{
    if(atEnd.current)alignEnd();
    else if(historyStart<previous.current.historyStart){
      lastOffset.current+=height-previous.current.height;
      ref.current?.scrollTo({y:lastOffset.current,animated:false});
    }
    previous.current={height,historyStart};
  },[alignEnd,historyStart]);
  return {ref, onLayout: alignEnd, onContentSizeChange: resized, onScroll, scrollEventThrottle: 16};
}
