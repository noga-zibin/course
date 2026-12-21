import {LoadingSpinner} from './LoadingSpinner';
import React,{useEffect,useState} from 'react';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {BugGlyph} from './BugGlyph';
import {MenuGlyph} from './MenuGlyph';
import {FocusGlyph} from './FocusGlyph';
import {HistoryGlyph,historyButtons} from './HistoryGlyph';
import {copyText} from '../platform/i18n';
import {needsThirdStatusLine,bugButtonLabel,focusButtonLabel,openBugReport,type BugButtonProps} from './bugControl';
import {bugControlOrigin,DOCKED_REPORT_BUTTON_WIDTH,MATCH_DOCK_HEIGHT,matchControlsSize,matchDockButtonWidth,matchDockSize} from './bugPosition';
import {recordDiagnosticEvent} from '../core/diagnostics';
export function BugButton({toolbarLinks,onMenuPress,menuLabel,menuCount=0,menuExpanded=false,history,matchStatus,compactTurnNames,matchClock,focused=false,onToggleFocus}:BugButtonProps){
  const insets=useSafeAreaInsets();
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
  const point=bugControlOrigin(screen.width,screen.height,insets,size,screen);
  const buttons=docked&&history?historyButtons(history):[];
  useEffect(()=>{
    const resized=()=>setScreen(viewport());
    window.addEventListener('resize',resized);window.visualViewport?.addEventListener('resize',resized);window.visualViewport?.addEventListener('scroll',resized);
    return()=>{window.removeEventListener('resize',resized);window.visualViewport?.removeEventListener('resize',resized);window.visualViewport?.removeEventListener('scroll',resized);};
  },[]);
  const reportSlots=grouped?2:1;
  const slotWidth=matchDockButtonWidth(controlWidth-reportSlots*DOCKED_REPORT_BUTTON_WIDTH,buttons.length+Number(Boolean(onMenuPress)));
  const buttonStyle:React.CSSProperties={flex:docked?'0 0 auto':1,width:docked?(split?44:slotWidth):undefined,minWidth:0,height:docked?44:'100%',padding:0,display:'flex',alignItems:'center',justifyContent:'center',background:'transparent',border:0,borderRadius:7,cursor:'pointer',touchAction:'none',userSelect:'none'};
  const reportButtonStyle=docked?{...buttonStyle,width:DOCKED_REPORT_BUTTON_WIDTH}:buttonStyle;
  const reportControls=<>
    {grouped&&onToggleFocus&&<button type="button" data-testid="match-focus-button" aria-label={focusButtonLabel(focused)} title={focusButtonLabel(focused)} onClick={onToggleFocus} style={reportButtonStyle}><FocusGlyph focused={focused}/></button>}
    <button type="button" data-testid="bug-report-button" aria-label={bugButtonLabel()} title={bugButtonLabel()} onClick={openBugReport} style={reportButtonStyle}><BugGlyph/></button>
  </>;
  return <div data-testid={grouped?'match-floating-controls':undefined} data-match-controls={docked?'docked':'focused'} dir="ltr"
    style={{position:'fixed',top:point.y,left:point.x,width:controlWidth,height:controlHeight,boxSizing:'border-box',display:'flex',background:'#171c2a',border:'1px solid #3b4760',borderRadius:8,zIndex:10}}>
    {docked&&onMenuPress&&<button type="button" data-testid="match-menu-button" aria-label={(menuLabel??copyText('Match menu'))} title={(menuLabel??copyText('Match menu'))} aria-description={menuCount?String(menuCount):undefined} aria-expanded={menuExpanded} onClick={onMenuPress} style={buttonStyle}><MenuGlyph count={menuCount}/></button>}
    {buttons.map((control,index)=><button key={control.id} type="button" data-testid={control.id} aria-label={control.label} title={control.label} aria-busy={control.busy} disabled={control.disabled}
      onClick={()=>{recordDiagnosticEvent('press',{label:control.label});control.onPress();}} style={{...buttonStyle,...(split?{position:'absolute' as const,top:45,left:index*44}:{}),opacity:control.disabled?.35:1,cursor:control.disabled?'default':'pointer'}}>{control.busy?<LoadingSpinner decorative color="#eef0f5"/>:<HistoryGlyph kind={control.kind}/>}</button>)}
    {docked&&(matchStatus||matchClock)&&<div style={{flex:1,alignSelf:'center',...(split?{position:'absolute',left:44*buttons.length,right:0,top:47}:{}),minWidth:0,marginInline:6,textAlign:'right'}}>
      {matchStatus&&<span data-testid="history-status" aria-live="polite" title={matchStatus} aria-label={matchStatus} dir="auto" style={{fontSize:timedRow||threeLines?12:14,fontWeight:600,lineHeight:timedRow?'13px':threeLines?'14px':'18px',wordBreak:timedRow?'break-all':'normal',color:'#d7e0ed',display:'-webkit-box',WebkitLineClamp:timedRow?2:matchClock?1:threeLines?3:2,WebkitBoxOrient:'vertical',overflow:'hidden',overflowWrap:'anywhere'}}>{statusText}</span>}
      {matchClock}
    </div>}
    {docked?toolbarLinks(reportControls,screen.width-insets.left-insets.right):reportControls}
  </div>;
}
