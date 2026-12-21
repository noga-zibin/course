import {LoadingSpinner} from './LoadingSpinner';
import React,{useCallback,useEffect,useLayoutEffect,useMemo,useRef} from 'react';
import {findNodeHandle,Platform,Pressable,StyleSheet,Text,View,useWindowDimensions} from 'react-native';
import {Gesture,GestureDetector} from 'react-native-gesture-handler';
import Animated,{useAnimatedStyle,useSharedValue,withDelay,withTiming} from 'react-native-reanimated';
import {scheduleOnRN,scheduleOnUI} from 'react-native-worklets';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {BugGlyph} from './BugGlyph';
import {MenuGlyph} from './MenuGlyph';
import {FocusGlyph} from './FocusGlyph';
import {HistoryGlyph,historyButtons} from './HistoryGlyph';
import {copyText} from '../platform/i18n';
import {needsThirdStatusLine,bugButtonLabel,focusButtonLabel,openBugReport,toggleFocusFromButton,type BugButtonProps} from './bugControl';
import {bugBounds,clampBugPoint,DOCKED_REPORT_BUTTON_WIDTH,MATCH_DOCK_HEIGHT,matchControlsSize,matchDockButtonWidth,matchDockSize,normalizedBugPoint,resolveBugPoint,setBugPosition,useBugPosition,type BugBounds,type BugPoint} from './bugPosition';
import {recordDiagnosticEvent,recordDiagnosticLog} from '../core/diagnostics';
import {protectBugControlGesture} from '../platform/legacy';
import {createBugGestureProtection} from './bugGestureProtection';
export function BugButton({toolbarLinks,onMenuPress,menuLabel,menuCount=0,menuExpanded=false,history,matchStatus,compactTurnNames,matchClock,focused=false,onToggleFocus}:BugButtonProps){
  const insets=useSafeAreaInsets(),{width,height}=useWindowDimensions(),saved=useBugPosition();
  const grouped=Boolean(onToggleFocus),docked=!focused,compact=matchControlsSize(width,insets);
  const size=docked?matchDockSize(width,insets,Boolean(history)):compact;
  const {width:controlWidth,height:controlHeight}=size;
  const split=docked&&size.height>MATCH_DOCK_HEIGHT;
  // The five replay controls leave only 76px for a turn at 320px.
  // Keep two lines for the active name above a 16px countdown.
  const timedRow=split&&Boolean(matchClock);
  const statusText=(timedRow||(split&&controlWidth<350))&&compactTurnNames?compactTurnNames:matchStatus;
  const threeLines=split&&!matchClock&&needsThirdStatusLine(controlWidth,statusText);
  const bounds=bugBounds(width,height,insets,undefined,size);
  const point=resolveBugPoint(docked?null:saved,bounds);
  const translation=useSharedValue(point);
  const limits=useSharedValue(bounds);
  const origin=useSharedValue(point);
  const dragging=useSharedValue(false);
  const buttons=docked&&history?historyButtons(history):[];
  const reportSlots=grouped?2:1;
  const fixedSlots=docked?Number(Boolean(onMenuPress)):reportSlots;
  const hasDockedMenu=docked&&Boolean(onMenuPress);
  const slots=fixedSlots+buttons.length;
  const slotWidth=split?44:docked?matchDockButtonWidth(controlWidth-reportSlots*DOCKED_REPORT_BUTTON_WIDTH,slots):(controlWidth-2)/slots;
  const buttonHeight=split?44:controlHeight-2;
  const disabledSlots=buttons.reduce((mask,button,i)=>button.disabled?mask|(1<<(i+fixedSlots)):mask,0);
  const pressedSlot=useSharedValue(0),pressedOpacity=useSharedValue(0);
  const pressedStyle=useAnimatedStyle(()=>({opacity:pressedOpacity.value,transform:[{translateX:pressedSlot.value*slotWidth}]}));
  const timing=useSharedValue({start:0,last:0,inputs:0,maxGap:0,slowGaps:0});
  useLayoutEffect(()=>{
    scheduleOnUI((nextBounds:BugBounds,nextPoint:BugPoint)=>{
      'worklet';
      limits.value=nextBounds;
      if(!dragging.value)translation.value=nextPoint;
    },bounds,point);
  },[bounds.left,bounds.top,bounds.right,bounds.bottom,point.x,point.y,dragging,limits,translation]);
  const style=useAnimatedStyle(()=>({
    transform:[{translateX:translation.value.x},{translateY:translation.value.y}],
  }));
  const nativeView=useRef<React.ComponentRef<typeof View>>(null);
  const protectionReported=useRef<boolean|undefined>(undefined);
  const protection=useRef<ReturnType<typeof createBugGestureProtection>|null>(null);
  useEffect(()=>{
    if(Platform.OS!=='android'||Number(Platform.Version)<29)return;
    const registration=createBugGestureProtection({
      getTag:()=>findNodeHandle(nativeView.current)??null,protect:protectBugControlGesture,
      afterFrame:callback=>{const id=requestAnimationFrame(callback);return()=>cancelAnimationFrame(id);},
      later:callback=>{const id=setTimeout(callback,50);return()=>clearTimeout(id);},
      onResult:result=>{
        if(protectionReported.current===result.protected)return;
        protectionReported.current=result.protected;
        if(result.protected)recordDiagnosticEvent('bug_control_gesture_protected',{attempts:result.attempts});
        else recordDiagnosticLog('warn','bug_gesture_exclusion',result);
      },
    });
    protection.current=registration;
    registration.register();
    return()=>{registration.dispose();protection.current=null;};
  },[]);
  const protectGesture=()=>protection.current?.register();
  const commitDrag=useCallback((placed:BugPoint,endBounds:BugBounds,trace:{start:number;inputs:number;maxGap:number;slowGaps:number},
                   endedAt:number,canceled:boolean,cursor:BugPoint)=>{
    if(docked&&!canceled){
      const floatingBounds=bugBounds(width,height,insets,undefined,compact);
      placed=clampBugPoint({x:cursor.x-compact.width/2,y:cursor.y-compact.height/2},floatingBounds);
      setBugPosition(normalizedBugPoint(placed,floatingBounds));
      onToggleFocus?.();
    }else if(!docked)setBugPosition(normalizedBugPoint(placed,endBounds));
    recordDiagnosticEvent('drag_performance',{
      surface:'floating_controls',execution:'native_ui',outcome:canceled?'cancelled':'released',
      input_events:trace.inputs,duration_ms:endedAt-trace.start,max_ui_update_gap_ms:trace.maxGap,
      ui_gaps_over_34ms:trace.slowGaps,js_release_delay_ms:Math.max(0,Date.now()-endedAt),
    });
    if(!canceled)recordDiagnosticEvent('bug_control_moved',{x:Math.round(placed.x),y:Math.round(placed.y)});
  },[compact.width,compact.height,docked,height,insets,onToggleFocus,width]);
  const move=useCallback((x:number,y:number)=>{
    'worklet';
    const box=limits.value;
    translation.value={
      x:Math.max(box.left,Math.min(box.right,origin.value.x+x)),
      y:Math.max(box.top,Math.min(box.bottom,origin.value.y+y)),
    };
  },[limits,origin,translation]);
  // The direct detector attaches to the transformed control itself. A separate
  // layout-less detector host gives Android accessibility a zero-height parent.
  const pan=useMemo(()=>Gesture.Pan().enabled(grouped).minDistance(5).maxPointers(1)
    .runOnJS(false).cancelsTouchesInView(true)
    .onTouchesDown((event,manager)=>{
      'worklet';
      const touch=event.changedTouches[0];if(!touch)return;
      const x=touch.x>=0&&touch.x<=controlWidth?touch.x:touch.absoluteX-translation.value.x;
      const y=touch.y>=0&&touch.y<=controlHeight?touch.y:touch.absoluteY-translation.value.y;
      // Leave the menu press to its Pressable, even if the finger shifts.
      if(hasDockedMenu&&x>=1&&x<=1+slotWidth&&y>=1&&y<=1+buttonHeight){
        manager.fail();
        return;
      }
      const slot=Math.min(slots-1,Math.max(0,Math.floor((x-1)/slotWidth)));
      pressedSlot.value=slot;
      pressedOpacity.value=!split&&x>=0 && x<slots*slotWidth && y>=0 && y<=buttonHeight && !(disabledSlots&(1<<slot))?1:0;
    })
    .onTouchesUp(()=>{
      'worklet';
      pressedOpacity.value=withDelay(65,withTiming(0,{duration:65}));
    })
    .onTouchesCancelled(()=>{'worklet';pressedOpacity.value=withTiming(0,{duration:90});})
    .onStart(event=>{
      'worklet';
      const now=Date.now();
      pressedOpacity.value=0;
      origin.value=translation.value;
      dragging.value=true;
      timing.value={start:now,last:now,inputs:0,maxGap:0,slowGaps:0};
      move(event.translationX,event.translationY);
    })
    .onUpdate(event=>{
      'worklet';
      const now=Date.now(),previous=timing.value,gap=Math.max(0,now-previous.last);
      timing.value={start:previous.start,last:now,inputs:previous.inputs+1,
        maxGap:Math.max(previous.maxGap,gap),slowGaps:previous.slowGaps+(gap>=34?1:0)};
      move(event.translationX,event.translationY);
    })
    .onEnd((event,success)=>{
      'worklet';
      if(success)move(event.translationX,event.translationY);
      else if(docked)translation.value=origin.value;
      dragging.value=false;
      scheduleOnRN(commitDrag,translation.value,limits.value,timing.value,Date.now(),!success,{x:event.absoluteX,y:event.absoluteY});
    }),[split,buttonHeight,commitDrag,controlHeight,controlWidth,disabledSlots,docked,dragging,grouped,hasDockedMenu,limits,move,origin,pressedOpacity,pressedSlot,slots,slotWidth,timing,translation]);
  const buttonStyle=({pressed,focused}:any)=>[styles.button,{height:buttonHeight},docked&&{flex:0,width:slotWidth},pressed&&{backgroundColor:'#465572'},focused&&{outlineColor:'#70d5ff',outlineStyle:'solid',outlineWidth:2}];
  const reportButtonStyle=(state:Parameters<typeof buttonStyle>[0])=>[buttonStyle(state),docked&&{width:DOCKED_REPORT_BUTTON_WIDTH}];
  const reportControls=<>
    {onToggleFocus&&<Pressable android_ripple={{color:'#465572'}} accessibilityRole="button" accessibilityLabel={focusButtonLabel(focused)}
      onPress={()=>toggleFocusFromButton(focused,onToggleFocus)} style={reportButtonStyle} testID="match-focus-button"><FocusGlyph focused={focused}/></Pressable>}
    <Pressable android_ripple={{color:'#465572'}} accessibilityRole="button" accessibilityLabel={bugButtonLabel()}
      onPress={openBugReport} style={reportButtonStyle} testID="bug-report-button"><BugGlyph/></Pressable>
  </>;
  return <GestureDetector gesture={pan}><Animated.View ref={nativeView} collapsable={false} onLayout={protectGesture} testID={grouped?'match-floating-controls':undefined} style={[styles.position,{left:0,top:0,width:controlWidth,height:controlHeight},style]}>
    <Animated.View pointerEvents="none" accessible={false} style={[styles.pressHighlight,{width:slotWidth,height:buttonHeight},pressedStyle]}/>
    {docked&&onMenuPress&&<Pressable android_ripple={{color:'#465572'}} accessibilityRole="button" accessibilityLabel={(menuLabel??copyText('Match menu'))} accessibilityHint={menuCount?String(menuCount):undefined} accessibilityState={{expanded:menuExpanded}}
      onPress={onMenuPress} style={buttonStyle} testID="match-menu-button"><MenuGlyph count={menuCount}/></Pressable>}
    {buttons.map((control,index)=><Pressable android_ripple={{color:'#465572'}} key={control.id} accessibilityRole="button" accessibilityLabel={control.label} accessibilityState={{disabled:control.disabled,busy:control.busy}} disabled={control.disabled}
      onPress={()=>{if(!control.disabled){recordDiagnosticEvent('press',{label:control.label});control.onPress();}}} style={state=>[buttonStyle(state),split&&{position:'absolute',left:index*slotWidth,top:45},control.disabled&&styles.disabled]} testID={control.id}>{control.busy?<LoadingSpinner decorative color="#eef0f5"/>:<HistoryGlyph kind={control.kind}/>}</Pressable>)}
    {docked&&(matchStatus||matchClock)&&<View pointerEvents="none" style={[styles.historySummary,split&&{position:'absolute',left:44*buttons.length,right:0,top:47}]}>
      {matchStatus&&<Text testID="history-status" accessibilityLabel={matchStatus} accessibilityLiveRegion="polite" numberOfLines={timedRow?2:matchClock?1:threeLines?3:2} adjustsFontSizeToFit={timedRow} minimumFontScale={0.9} style={[styles.historyStatus,threeLines&&{fontSize:12,lineHeight:14},timedRow&&{fontSize:12,lineHeight:13}]}>{statusText}</Text>}
      {matchClock}
    </View>}
    {docked?toolbarLinks(reportControls,width-insets.left-insets.right):reportControls}
  </Animated.View></GestureDetector>;
}
const styles=StyleSheet.create({position:{position:'absolute',flexDirection:'row',direction:'ltr',backgroundColor:'#171c2a',borderWidth:1,borderColor:'#3b4760',borderRadius:8,zIndex:2147483647,elevation:100},
  pressHighlight:{position:'absolute',left:0,top:0,backgroundColor:'#465572',borderRadius:7},
  button:{flex:1,minWidth:0,alignItems:'center',justifyContent:'center',borderRadius:7},disabled:{opacity:.35},
  historySummary:{flex:1,minWidth:0,alignSelf:'center',alignItems:'flex-end',marginHorizontal:8},
  historyStatus:{maxWidth:'100%',fontSize:14,fontWeight:'600',textAlign:'right',color:'#d7e0ed'}});
