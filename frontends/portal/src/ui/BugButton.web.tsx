import {LoadingSpinner} from './LoadingSpinner';
import React,{useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {BugGlyph} from './BugGlyph';
import {MenuGlyph} from './MenuGlyph';
import {FocusGlyph} from './FocusGlyph';
import {HistoryGlyph,historyButtons} from './HistoryGlyph';
import {copyText} from '../platform/i18n';
import {needsThirdStatusLine,bugButtonLabel,focusButtonLabel,openBugReport,toggleFocusFromButton,type BugButtonProps} from './bugControl';
import {bugBounds,clampBugPoint,DOCKED_REPORT_BUTTON_WIDTH,isBugDrag,MATCH_DOCK_HEIGHT,matchControlsSize,matchDockButtonWidth,matchDockSize,normalizedBugPoint,resolveBugPoint,setBugPosition,useBugPosition,type BugPoint} from './bugPosition';
import {recordDiagnosticEvent} from '../core/diagnostics';
import {createDragFrames} from '../core/dragFrames';
export function BugButton({toolbarLinks,onMenuPress,menuLabel,menuCount=0,menuExpanded=false,history,matchStatus,compactTurnNames,matchClock,focused=false,onToggleFocus}:BugButtonProps){
  const insets=useSafeAreaInsets(),saved=useBugPosition();
  const viewport=()=>({width:Math.min(window.visualViewport?.width??window.innerWidth,document.documentElement.clientWidth||window.innerWidth),height:window.visualViewport?.height??window.innerHeight,
    x:window.visualViewport?.offsetLeft??0,y:window.visualViewport?.offsetTop??0});
  const [screen,setScreen]=useState(viewport);
  const grouped=Boolean(onToggleFocus),docked=!focused;
  const compact=matchControlsSize(screen.width,insets);
  const size=docked?matchDockSize(screen.width,insets,Boolean(history)):compact;
  const {width:controlWidth,height:controlHeight}=size;
  const split=docked&&size.height>MATCH_DOCK_HEIGHT;
  // The five replay controls leave only 76px for a turn at 320px.
  // Keep two lines for the active name above a 16px countdown.
  const timedRow=split&&Boolean(matchClock);
  const statusText=(timedRow||(split&&controlWidth<350))&&compactTurnNames?compactTurnNames:matchStatus;
  const threeLines=split&&!matchClock&&needsThirdStatusLine(controlWidth,statusText);
  const bounds=bugBounds(screen.width,screen.height,insets,screen,size);
  const point=resolveBugPoint(docked?null:saved,bounds);
  const buttons=docked&&history?historyButtons(history):[];
  const current=useRef({bounds,point});current.current={bounds,point};
  const drag=useRef<{id:number;start:BugPoint;origin:BugPoint;next?:BugPoint}|null>(null),suppressClick=useRef(false);
  const control=useRef<HTMLDivElement>(null);
  const dragFrames=useMemo(()=>createDragFrames<BugPoint>('floating_controls'),[]);
  function moveControl(value:BugPoint){
    if(control.current)control.current.style.transform=`translate3d(${value.x}px,${value.y}px,0)`;
  }
  function placeControl(value:BugPoint){
    const bounds=current.current.bounds,placed=clampBugPoint(value,bounds);
    moveControl(placed);
    setBugPosition(normalizedBugPoint(placed,bounds));
    return placed;
  }
  useLayoutEffect(()=>{
    if(!drag.current?.next)moveControl(point);
  },[point.x,point.y]);
  useEffect(()=>()=>dragFrames.finish('cancelled'),[dragFrames]);
  useEffect(()=>{
    const resized=()=>setScreen(viewport());
    window.addEventListener('resize',resized);window.visualViewport?.addEventListener('resize',resized);window.visualViewport?.addEventListener('scroll',resized);
    return()=>{window.removeEventListener('resize',resized);window.visualViewport?.removeEventListener('resize',resized);window.visualViewport?.removeEventListener('scroll',resized);};
  },[]);
  const pointerHandlers=(activate:()=>void,disabled=false)=>({
    onPointerDown:(event:React.PointerEvent<HTMLButtonElement>)=>{
      if(disabled||!event.isPrimary||event.button!==0)return;
      suppressClick.current=false;
      if(!grouped)return;
      event.currentTarget.style.setProperty('--press-background','#465572');
      drag.current={id:event.pointerId,start:{x:event.clientX,y:event.clientY},origin:current.current.point};
      event.currentTarget.setPointerCapture(event.pointerId);
    },
    onPointerMove:(event:React.PointerEvent<HTMLButtonElement>)=>{
      const value=drag.current;if(!value||value.id!==event.pointerId)return;
      const dx=event.clientX-value.start.x,dy=event.clientY-value.start.y;
      if(!value.next&&!isBugDrag(dx,dy))return;
      value.next=clampBugPoint({x:value.origin.x+dx,y:value.origin.y+dy},current.current.bounds);
      suppressClick.current=true;event.preventDefault();
      dragFrames.move(value.next,moveControl);
    },
    onPointerUp:(event:React.PointerEvent<HTMLButtonElement>)=>{
      event.currentTarget.style.removeProperty('--press-background');
      const value=drag.current;if(!value||value.id!==event.pointerId)return;
      const dx=event.clientX-value.start.x,dy=event.clientY-value.start.y;
      drag.current=null;suppressClick.current=true;event.preventDefault();
      dragFrames.finish('released');
      if(value.next||isBugDrag(dx,dy)){
        const floatingBounds=bugBounds(screen.width,screen.height,insets,screen,compact);
        const final=docked?clampBugPoint({x:event.clientX-compact.width/2,y:event.clientY-compact.height/2},floatingBounds)
          :placeControl({x:value.origin.x+dx,y:value.origin.y+dy});
        if(docked){setBugPosition(normalizedBugPoint(final,floatingBounds));onToggleFocus?.();}
        recordDiagnosticEvent('bug_control_moved',{x:Math.round(final.x),y:Math.round(final.y)});
      }else{
        const box=event.currentTarget.getBoundingClientRect();
        if(!disabled&&event.clientX>=box.left&&event.clientX<=box.right&&event.clientY>=box.top&&event.clientY<=box.bottom)activate();
      }
      if(event.currentTarget.hasPointerCapture(event.pointerId))event.currentTarget.releasePointerCapture(event.pointerId);
    },
    onLostPointerCapture:(event:React.PointerEvent<HTMLButtonElement>)=>{
      event.currentTarget.style.removeProperty('--press-background');
      const value=drag.current;if(value?.id!==event.pointerId)return;
      drag.current=null;suppressClick.current=true;
      dragFrames.finish('cancelled');
      if(docked)moveControl(point);
      else if(value.next)placeControl(value.next);
    },
    onClick:(event:React.MouseEvent<HTMLButtonElement>)=>{if(disabled||suppressClick.current&&event.detail!==0){suppressClick.current=false;event.preventDefault();event.stopPropagation();return;}activate();},
  });
  const reportSlots=grouped?2:1;
  const slotWidth=matchDockButtonWidth(controlWidth-reportSlots*DOCKED_REPORT_BUTTON_WIDTH,buttons.length+Number(Boolean(onMenuPress)));
  const buttonStyle:React.CSSProperties={flex:docked?'0 0 auto':1,width:docked?(split?44:slotWidth):undefined,minWidth:0,height:docked?44:'100%',padding:0,display:'flex',alignItems:'center',justifyContent:'center',background:'var(--press-background, transparent)',border:0,borderRadius:7,cursor:grouped?'grab':'pointer',touchAction:'none',userSelect:'none'};
  const reportButtonStyle=docked?{...buttonStyle,width:DOCKED_REPORT_BUTTON_WIDTH}:buttonStyle;
  const reportControls=<>
    {grouped&&onToggleFocus&&<button type="button" data-testid="match-focus-button" aria-label={focusButtonLabel(focused)} title={focusButtonLabel(focused)} {...pointerHandlers(()=>toggleFocusFromButton(focused,onToggleFocus))} style={reportButtonStyle}><FocusGlyph focused={focused}/></button>}
    <button type="button" data-testid="bug-report-button" aria-label={bugButtonLabel()} title={bugButtonLabel()} {...pointerHandlers(openBugReport)} style={reportButtonStyle}><BugGlyph/></button>
  </>;
  return <div ref={control} data-testid={grouped?'match-floating-controls':undefined} data-match-controls={docked?'docked':'focused'} dir="ltr"
    style={{position:'fixed',top:0,left:0,width:controlWidth,height:controlHeight,boxSizing:'border-box',display:'flex',background:'#171c2a',border:'1px solid #3b4760',borderRadius:8,zIndex:10}}>
    {docked&&onMenuPress&&<button type="button" data-testid="match-menu-button" aria-label={(menuLabel??copyText('Match menu'))} title={(menuLabel??copyText('Match menu'))} aria-description={menuCount?String(menuCount):undefined} aria-expanded={menuExpanded} onClick={onMenuPress} style={{...buttonStyle,cursor:'pointer'}}><MenuGlyph count={menuCount}/></button>}
    {buttons.map((control,index)=><button key={control.id} type="button" data-testid={control.id} aria-label={control.label} title={control.label} aria-busy={control.busy} disabled={control.disabled}
      {...pointerHandlers(()=>{recordDiagnosticEvent('press',{label:control.label});control.onPress();},control.disabled)} style={{...buttonStyle,...(split?{position:'absolute' as const,top:45,left:index*44}:{}),opacity:control.disabled?.35:1,cursor:control.disabled?'default':'grab'}}>{control.busy?<LoadingSpinner decorative color="#eef0f5"/>:<HistoryGlyph kind={control.kind}/>}</button>)}
    {docked&&(matchStatus||matchClock)&&<div style={{flex:1,alignSelf:'center',...(split?{position:'absolute',left:44*buttons.length,right:0,top:47}:{}),minWidth:0,marginInline:6,textAlign:'right'}}>
      {matchStatus&&<span data-testid="history-status" aria-live="polite" title={matchStatus} aria-label={matchStatus} dir="auto" style={{fontSize:timedRow||threeLines?12:14,fontWeight:600,lineHeight:timedRow?'13px':threeLines?'14px':'18px',wordBreak:timedRow?'break-all':'normal',color:'#d7e0ed',display:'-webkit-box',WebkitLineClamp:timedRow?2:matchClock?1:threeLines?3:2,WebkitBoxOrient:'vertical',overflow:'hidden',overflowWrap:'anywhere'}}>{statusText}</span>}
      {matchClock}
    </div>}
    {docked?toolbarLinks(reportControls,screen.width-insets.left-insets.right):reportControls}
  </div>;
}
