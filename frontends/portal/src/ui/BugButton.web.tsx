import {BoardInputPending,LoadingSpinner} from './LoadingSpinner';
import React,{useEffect,useLayoutEffect,useRef,useState} from 'react';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {BugGlyph} from './BugGlyph';
import {MenuGlyph} from './MenuGlyph';
import {FocusGlyph} from './FocusGlyph';
import {HistoryGlyph,historyButtons} from './HistoryGlyph';
import {copyText} from '../platform/i18n';
import {colors} from './components';
import {matchDockStatus,bugButtonLabel,focusButtonLabel,openBugReport,type BugButtonProps} from './bugControl';
import {bugControlOrigin,clampOffset,fullscreenTravel,type BugPoint,DOCKED_REPORT_BUTTON_WIDTH,MATCH_DOCK_HEIGHT,matchControlsSize,matchDockButtonWidth,matchDockSize} from './bugPosition';
import {recordDiagnosticEvent} from '../core/diagnostics';
export function BugButton({toolbarLinks,onMenuPress,menuLabel,menuCount=0,menuExpanded=false,history,matchStatus,matchPending,compactTurnNames,matchClock,focused=false,onToggleFocus}:BugButtonProps){
  const insets=useSafeAreaInsets();
  const viewport=()=>({width:Math.min(window.visualViewport?.width??window.innerWidth,document.documentElement.clientWidth||window.innerWidth),height:window.visualViewport?.height??window.innerHeight,
    x:window.visualViewport?.offsetLeft??0,y:window.visualViewport?.offsetTop??0});
  const [screen,setScreen]=useState(viewport);
  const grouped=Boolean(onToggleFocus),docked=!(focused&&grouped);
  const compact=matchControlsSize(screen.width,insets);
  const size=docked?matchDockSize(screen.width,insets,Boolean(history)):compact;
  const {width:controlWidth,height:controlHeight}=size;
  const split=docked&&size.height>MATCH_DOCK_HEIGHT;
  const {timedRow,statusText,threeLines,lineCount}=matchDockStatus(controlWidth,split,{
    matchClock,matchStatus,compactTurnNames,
  });
  const compactPending=controlWidth<(split?350:820);
  const statusLine:React.CSSProperties={display:'flex',alignItems:'center',justifyContent:'flex-end',gap:4};
  const statusStyle:React.CSSProperties={
    fontSize:timedRow||threeLines?12:14,fontWeight:600,lineHeight:timedRow?'13px':threeLines?'14px':'18px',
    wordBreak:timedRow?'break-all':'normal',color:'#d7e0ed',display:'-webkit-box',WebkitLineClamp:lineCount,
    WebkitBoxOrient:'vertical',overflow:'hidden',overflowWrap:'anywhere',
  };
  const point=bugControlOrigin(screen.width,screen.height,insets,size,screen);
  const buttons=docked&&history?historyButtons(history):[];
  useEffect(()=>{
    const resized=()=>setScreen(viewport());
    window.addEventListener('resize',resized);window.visualViewport?.addEventListener('resize',resized);window.visualViewport?.addEventListener('scroll',resized);
    return()=>{window.removeEventListener('resize',resized);window.visualViewport?.removeEventListener('resize',resized);window.visualViewport?.removeEventListener('scroll',resized);};
  },[]);
  const reportSlots=grouped?2:1;
  const slotWidth=matchDockButtonWidth(controlWidth-reportSlots*DOCKED_REPORT_BUTTON_WIDTH,buttons.length+Number(Boolean(onMenuPress)));
  const buttonStyle:React.CSSProperties={flex:docked?'0 0 auto':1,width:docked?(split?44:slotWidth):undefined,minWidth:0,height:docked?44:'100%',padding:0,display:'flex',alignItems:'center',justifyContent:'center',background:'transparent',border:0,borderRadius:7,cursor:docked?'pointer':'grab',userSelect:'none'};
  const reportButtonStyle=docked?{...buttonStyle,width:DOCKED_REPORT_BUTTON_WIDTH}:buttonStyle;
  const reportControls=<>
    {grouped&&onToggleFocus&&<button type="button" data-testid="match-focus-button" aria-label={focusButtonLabel(focused)} title={focusButtonLabel(focused)} onClick={onToggleFocus} style={reportButtonStyle}><FocusGlyph focused={focused}/></button>}
    <button type="button" data-testid="bug-report-button" aria-label={bugButtonLabel()} title={bugButtonLabel()} onClick={openBugReport} style={reportButtonStyle}><BugGlyph/></button>
  </>;
  const frame:React.CSSProperties={position:'fixed',top:point.y,left:point.x,width:controlWidth,height:controlHeight,boxSizing:'border-box',display:'flex',background:colors.surface,border:`1px solid ${colors.border}`,borderRadius:8,zIndex:10,userSelect:'none'};
  if(!docked)return <FullscreenControls frame={frame} travel={fullscreenTravel(screen.width,screen.height,insets)}
    pending={matchPending}>{reportControls}</FullscreenControls>;
  return <div data-testid={grouped?'match-floating-controls':undefined} data-match-controls="docked" dir="ltr" style={frame}>
    {onMenuPress&&<button type="button" data-testid="match-menu-button" aria-label={(menuLabel??copyText('Match menu'))} title={(menuLabel??copyText('Match menu'))} aria-description={menuCount?String(menuCount):undefined} aria-expanded={menuExpanded} onClick={onMenuPress} style={buttonStyle}><MenuGlyph count={menuCount}/></button>}
    {buttons.map((control,index)=><button key={control.id} type="button" data-testid={control.id} aria-label={control.label} title={control.label} aria-busy={control.busy} disabled={control.disabled}
      onClick={()=>{recordDiagnosticEvent('press',{label:control.label});control.onPress();}} style={{...buttonStyle,...(split?{position:'absolute' as const,top:45,left:index*44}:{}),opacity:control.disabled?.35:1,cursor:control.disabled?'default':'pointer'}}>{control.busy?<LoadingSpinner decorative color="#eef0f5"/>:<HistoryGlyph kind={control.kind}/>}</button>)}
    {(matchPending||matchStatus||matchClock)&&<div style={{flex:1,alignSelf:'center',...(split?{position:'absolute',left:44*buttons.length,right:0,top:47}:{}),minWidth:0,marginInline:6,textAlign:'right'}}>
      {(matchPending||matchStatus)&&<div style={statusLine}>
        {matchPending?<BoardInputPending compact={compactPending}/>:<span data-testid="history-status" aria-live="polite" title={matchStatus} aria-label={matchStatus} dir="auto"
          style={statusStyle}>{statusText}</span>}
      </div>}
      {matchClock}
    </div>}
    {toolbarLinks(reportControls,screen.width-insets.left-insets.right)}
  </div>;
}

function FullscreenControls({frame,travel,pending,children}:{
  frame:React.CSSProperties;travel:BugPoint;pending?:boolean;children:React.ReactNode;
}){
  const [offset,setOffset]=useState({x:0,y:0});
  const point=clampOffset(offset,travel);
  const rightSpace=travel.x-point.x;
  const leftSpace=point.x;
  const placeOnRight=rightSpace>=leftSpace;
  // On phones the status beside the pair can obscure the centered game
  // action. Use the nearer edge of the pair and grow toward free space.
  const stack=travel.x<560&&travel.y>=54;
  const availableSpace=Math.max(rightSpace,leftSpace)+(stack?Number(frame.width):0);
  const pendingPosition:React.CSSProperties=stack
    ? {...(point.y<=travel.y/2?{top:'calc(100% + 6px)'}:{bottom:'calc(100% + 6px)'}),
       ...(placeOnRight?{left:0}:{right:0})}
    : {top:'50%',transform:'translateY(-50%)',
       ...(placeOnRight?{left:'calc(100% + 6px)'}:{right:'calc(100% + 6px)'})};
  const drag=useRef<{id:number;start:BugPoint;origin:BugPoint;button:HTMLButtonElement|null;moved:boolean}|null>(null);
  const suppressClick=useRef(false);
  const pair=useRef<HTMLDivElement>(null);
  useLayoutEffect(()=>{
    const node=pair.current!;
    // A tap can unmount this pair before the browser synthesizes a click,
    // sending that click to the menu underneath. Only the pair owns the touch.
    const preventExtraClick=(event:TouchEvent)=>{if(event.cancelable)event.preventDefault();};
    node.addEventListener('touchstart',preventExtraClick,{passive:false});
    return()=>node.removeEventListener('touchstart',preventExtraClick);
  },[]);
  function move(event:React.PointerEvent<HTMLDivElement>){
    const active=drag.current;
    if(!active||active.id!==event.pointerId)return;
    const dx=event.clientX-active.start.x,dy=event.clientY-active.start.y;
    if(!active.moved&&dx*dx+dy*dy<25)return;
    active.moved=true;
    setOffset(clampOffset({x:active.origin.x+dx,y:active.origin.y+dy},travel));
  }
  return <div ref={pair} data-testid="match-floating-controls" data-match-controls="focused" dir="ltr"
    style={{...frame,touchAction:'none',transform:`translate3d(${point.x}px,${point.y}px,0)`}}
    onPointerDown={event=>{
      if(!event.isPrimary||event.button!==0||drag.current)return;
      suppressClick.current=false;
      const button=(event.target as Element).closest('button');
      drag.current={id:event.pointerId,start:{x:event.clientX,y:event.clientY},origin:point,button,moved:false};
      (button??event.currentTarget).setPointerCapture(event.pointerId);
    }}
    onPointerMove={move}
    onPointerUp={event=>{
      const active=drag.current;
      if(!active||active.id!==event.pointerId)return;
      move(event);
      drag.current=null;
      // Mobile browsers can omit the click after a swipe. Handle a fresh tap
      // on release, ignoring any follow-up click while preserving keyboard use.
      suppressClick.current=active.moved||event.pointerType==='touch';
      if(!active.moved&&event.pointerType==='touch'&&active.button){
        const box=active.button.getBoundingClientRect();
        if(event.clientX>=box.left&&event.clientX<=box.right&&event.clientY>=box.top&&event.clientY<=box.bottom){
          event.preventDefault();
          active.button.click();
        }
      }
    }}
    onLostPointerCapture={event=>{if(drag.current?.id===event.pointerId)drag.current=null;}}
    onClickCapture={event=>{
      if(suppressClick.current&&event.detail!==0){event.preventDefault();event.stopPropagation();}
    }}>
    {children}
    {pending&&<div style={{position:'absolute',...pendingPosition,
      display:'flex',width:'max-content',maxWidth:Math.max(0,availableSpace-6),boxSizing:'border-box',padding:'4px 8px',
      borderRadius:6,background:colors.surface,overflow:'hidden',pointerEvents:'none'}}>
      <BoardInputPending compact={availableSpace<150}/>
    </div>}
  </div>;
}
