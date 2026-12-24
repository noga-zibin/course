import {LoadingSpinner} from './LoadingSpinner';
import React,{useMemo} from 'react';
import {Gesture,GestureDetector} from 'react-native-gesture-handler';
import Animated,{useAnimatedStyle,useSharedValue} from 'react-native-reanimated';
import {Pressable,StyleSheet,Text,View,useWindowDimensions} from 'react-native';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {BugGlyph} from './BugGlyph';
import {MenuGlyph} from './MenuGlyph';
import {FocusGlyph} from './FocusGlyph';
import {HistoryGlyph,historyButtons} from './HistoryGlyph';
import {copyText} from '../platform/i18n';
import {needsThirdStatusLine,bugButtonLabel,focusButtonLabel,openBugReport,type BugButtonProps} from './bugControl';
import {bugControlOrigin,clampOffset,fullscreenTravel,type BugPoint,DOCKED_REPORT_BUTTON_WIDTH,MATCH_DOCK_HEIGHT,matchControlsSize,matchDockButtonWidth,matchDockSize} from './bugPosition';
import {recordDiagnosticEvent} from '../core/diagnostics';
export function BugButton({toolbarLinks,onMenuPress,menuLabel,menuCount=0,menuExpanded=false,history,matchStatus,matchPending,compactTurnNames,matchClock,focused=false,onToggleFocus}:BugButtonProps){
  const insets=useSafeAreaInsets(),{width,height}=useWindowDimensions();
  const grouped=Boolean(onToggleFocus),docked=!(focused&&grouped),compact=matchControlsSize(width,insets);
  const size=docked?matchDockSize(width,insets,Boolean(history)):compact;
  const {width:controlWidth,height:controlHeight}=size;
  const split=docked&&size.height>MATCH_DOCK_HEIGHT;
  // The five replay controls leave only 76px for a turn at 320px.
  // Keep two lines for the active name above a 16px countdown.
  const timedRow=split&&Boolean(matchClock);
  const statusText=(timedRow||(split&&controlWidth<350))&&compactTurnNames?compactTurnNames:matchStatus;
  const threeLines=split&&!matchClock&&needsThirdStatusLine(controlWidth,statusText);
  const point=bugControlOrigin(width,height,insets,size);
  const buttons=docked&&history?historyButtons(history):[];
  const reportSlots=grouped?2:1;
  const slots=buttons.length+Number(Boolean(onMenuPress));
  const slotWidth=split?44:matchDockButtonWidth(controlWidth-reportSlots*DOCKED_REPORT_BUTTON_WIDTH,slots);
  const buttonHeight=split?44:controlHeight-2;
  const buttonStyle=({pressed,focused}:any)=>[styles.button,{height:buttonHeight},docked&&{flex:0,width:slotWidth},pressed&&{backgroundColor:'#465572'},focused&&{outlineColor:'#70d5ff',outlineStyle:'solid',outlineWidth:2}];
  const reportButtonStyle=(state:Parameters<typeof buttonStyle>[0])=>[buttonStyle(state),docked&&{width:DOCKED_REPORT_BUTTON_WIDTH}];
  const reportControls=<>
    {onToggleFocus&&<Pressable android_ripple={{color:'#465572'}} accessibilityRole="button" accessibilityLabel={focusButtonLabel(focused)}
      onPress={onToggleFocus} style={reportButtonStyle} testID="match-focus-button"><FocusGlyph focused={focused}/></Pressable>}
    <Pressable android_ripple={{color:'#465572'}} accessibilityRole="button" accessibilityLabel={bugButtonLabel()}
      onPress={openBugReport} style={reportButtonStyle} testID="bug-report-button"><BugGlyph/></Pressable>
  </>;
  const frame={left:point.x,top:point.y,width:controlWidth,height:controlHeight};
  if(!docked)return <FullscreenControls frame={frame} travel={fullscreenTravel(width,height,insets)}>{reportControls}</FullscreenControls>;
  return <View testID={grouped?'match-floating-controls':undefined} style={[styles.position,frame]}>
    {onMenuPress&&<Pressable android_ripple={{color:'#465572'}} accessibilityRole="button" accessibilityLabel={(menuLabel??copyText('Match menu'))} accessibilityHint={menuCount?String(menuCount):undefined} accessibilityState={{expanded:menuExpanded}}
      onPress={onMenuPress} style={buttonStyle} testID="match-menu-button"><MenuGlyph count={menuCount}/></Pressable>}
    {buttons.map((control,index)=><Pressable android_ripple={{color:'#465572'}} key={control.id} accessibilityRole="button" accessibilityLabel={control.label} accessibilityState={{disabled:control.disabled,busy:control.busy}} disabled={control.disabled}
      onPress={()=>{if(!control.disabled){recordDiagnosticEvent('press',{label:control.label});control.onPress();}}} style={state=>[buttonStyle(state),split&&{position:'absolute',left:index*slotWidth,top:45},control.disabled&&styles.disabled]} testID={control.id}>{control.busy?<LoadingSpinner decorative color="#eef0f5"/>:<HistoryGlyph kind={control.kind}/>}</Pressable>)}
    {(matchStatus||matchClock)&&<View pointerEvents="none" style={[styles.historySummary,split&&{position:'absolute',left:44*buttons.length,right:0,top:47}]}>
      {matchStatus&&<View style={styles.statusLine}>{matchPending}<Text testID="history-status" accessibilityLabel={matchStatus} accessibilityLiveRegion="polite" numberOfLines={timedRow?2:matchClock?1:threeLines?3:2} adjustsFontSizeToFit={timedRow} minimumFontScale={0.9} style={[styles.historyStatus,threeLines&&{fontSize:12,lineHeight:14},timedRow&&{fontSize:12,lineHeight:13}]}>{statusText}</Text></View>}
      {matchClock}
    </View>}
    {toolbarLinks(reportControls,width-insets.left-insets.right)}
  </View>;
}
const styles=StyleSheet.create({position:{position:'absolute',flexDirection:'row',direction:'ltr',backgroundColor:'#171c2a',borderWidth:1,borderColor:'#3b4760',borderRadius:8,zIndex:2147483647,elevation:100},
  button:{flex:1,minWidth:0,alignItems:'center',justifyContent:'center',borderRadius:7},disabled:{opacity:.35},
  historySummary:{flex:1,minWidth:0,alignSelf:'center',alignItems:'flex-end',marginHorizontal:8},
  statusLine:{flexDirection:'row',alignItems:'center',justifyContent:'flex-end',gap:4,maxWidth:'100%'},
  historyStatus:{maxWidth:'100%',flexShrink:1,fontSize:14,fontWeight:'600',textAlign:'right',color:'#d7e0ed'}});

function FullscreenControls({frame,travel,children}:{
  frame:{left:number;top:number;width:number;height:number};travel:BugPoint;children:React.ReactNode;
}){
  const offset=useSharedValue({x:0,y:0});
  const start=useSharedValue({x:0,y:0});
  const {x,y}=travel;
  const style=useAnimatedStyle(()=>{
    const point=clampOffset(offset.value,{x,y});
    return {transform:[{translateX:point.x},{translateY:point.y}]};
  });
  const pan=useMemo(()=>Gesture.Pan().minDistance(5).maxPointers(1).cancelsTouchesInView(true)
    .onBegin(()=>{
      'worklet';
      start.value=clampOffset(offset.value,{x,y});
    })
    .onUpdate(event=>{
      'worklet';
      offset.value=clampOffset({x:start.value.x+event.translationX,y:start.value.y+event.translationY},{x,y});
    }),[offset,start,x,y]);
  return <GestureDetector gesture={pan}>
    <Animated.View collapsable={false} testID="match-floating-controls" style={[styles.position,frame,style]}>
      {children}
    </Animated.View>
  </GestureDetector>;
}
