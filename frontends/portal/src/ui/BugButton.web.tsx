import {LoadingSpinner} from './LoadingSpinner';
import React,{useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {BugGlyph} from './BugGlyph';
import {MenuGlyph} from './MenuGlyph';
import {FocusGlyph} from './FocusGlyph';
import {HistoryGlyph,historyButtons} from './HistoryGlyph';
import {copyText} from '../platform/i18n';
import {bugButtonLabel,focusButtonLabel,openBugReport,toggleFocusFromButton,type BugButtonProps} from './bugControl';
import {BUG_HEIGHT,BUG_WIDTH,bugBounds,clampBugPoint,DOCKED_REPORT_BUTTON_WIDTH,isBugDrag,MATCH_DOCK_HEIGHT,matchControlsSize,matchDockButtonWidth,matchDockSize,normalizedBugPoint,resolveBugPoint,setBugPosition,useBugPosition,type BugPoint} from './bugPosition';
import {recordDiagnosticEvent} from '../core/diagnostics';
import {createDragFrames} from '../core/dragFrames';
/** A manual popover participates in the browser top layer. A z-index alone
 * cannot rise above fullscreen content or a modal dialog. */
export function BugButton({toolbarLinks,onMenuPress,menuLabel,menuExpanded=false,history,matchStatus,matchClock,focused=false,onToggleFocus}:BugButtonProps={}){
  const [host,setHost]=useState<HTMLDivElement|null>(null);
  const [modalOpen,setModalOpen]=useState(false);
  const [reportOpen,setReportOpen]=useState(false);
  const [browserFullscreen,setBrowserFullscreen]=useState(false);
  const insets=useSafeAreaInsets(),saved=useBugPosition();
  const viewport=()=>({width:Math.min(window.visualViewport?.width??window.innerWidth,document.documentElement.clientWidth||window.innerWidth),height:window.visualViewport?.height??window.innerHeight,
    x:window.visualViewport?.offsetLeft??0,y:window.visualViewport?.offsetTop??0});
  const [screen,setScreen]=useState(viewport);
  const overlayOpen=modalOpen||browserFullscreen;
  const grouped=Boolean(onToggleFocus)&&!reportOpen&&!menuExpanded&&(!overlayOpen||focused);
  const docked=Boolean(toolbarLinks)&&!focused&&!overlayOpen&&!reportOpen&&!menuExpanded;
  const compact=matchControlsSize(screen.width,insets);
  const size=docked?matchDockSize(screen.width,insets,Boolean(history)):grouped?compact:{width:BUG_WIDTH,height:BUG_HEIGHT};
  const {width:controlWidth,height:controlHeight}=size;
  const split=docked&&size.height>MATCH_DOCK_HEIGHT;
  const bounds=bugBounds(screen.width,screen.height,insets,screen,size);
  const point=resolveBugPoint(docked?null:saved,bounds);
  const buttons=docked&&history?historyButtons({...history,disabled:history.disabled||modalOpen}):[];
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
  },[host,point.x,point.y,reportOpen]);
  useEffect(()=>()=>dragFrames.finish('cancelled'),[dragFrames]);
  useEffect(()=>{
    const resized=()=>setScreen(viewport());
    window.addEventListener('resize',resized);window.visualViewport?.addEventListener('resize',resized);window.visualViewport?.addEventListener('scroll',resized);
    return()=>{window.removeEventListener('resize',resized);window.visualViewport?.removeEventListener('resize',resized);window.visualViewport?.removeEventListener('scroll',resized);};
  },[]);
  useEffect(()=>{
    const node=document.createElement('div');node.setAttribute('data-portal-toolbar-host','true');node.setAttribute('popover','manual');
    Object.assign(node.style,{position:'fixed',inset:'0',width:'100%',height:'100%',margin:'0',padding:'0',border:'0',background:'transparent',pointerEvents:'none',zIndex:'2147483647',overflow:'visible'});
    const place=(promote=false)=>{
      const modals=Array.from(document.querySelectorAll('dialog[open]')).filter(dialog=>{try{return dialog.matches(':modal');}catch{return true;}});
      const portalModal=document.querySelector('[role="dialog"][aria-modal="true"]');
      setReportOpen(modals.some(dialog=>dialog.hasAttribute('data-bug-report-dialog')));
      setModalOpen(modals.length>0||Boolean(portalModal));
      setBrowserFullscreen(Boolean(document.fullscreenElement));
      // Native dialogs make outside nodes inert. The Portal modal also keeps
      // keyboard focus within its descendants, even for a top-layer popover.
      const active=document.activeElement?.closest('dialog');
      const parent=(active&&modals.includes(active)?active:modals[modals.length-1])||portalModal||document.fullscreenElement||document.body;
      const moved=node.parentElement!==parent;if(moved)parent.appendChild(node);
      if(typeof node.showPopover==='function'){
        try {if(promote&&node.matches(':popover-open'))node.hidePopover();if(!node.matches(':popover-open'))node.showPopover();}catch{/* Detached during an update. */}
      }else node.style.display='block';
    };
    const changed=(event:Event)=>{if(event.target!==node)place(true);};
    const observer=new MutationObserver(()=>place());
    place();setHost(node);document.addEventListener('fullscreenchange',changed);document.addEventListener('toggle',changed,true);
    observer.observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['open','role','aria-modal']});
    return()=>{observer.disconnect();document.removeEventListener('fullscreenchange',changed);document.removeEventListener('toggle',changed,true);node.remove();};
  },[]);
  const pointerHandlers=(activate:()=>void,disabled=false)=>({
    onPointerDown:(event:React.PointerEvent<HTMLButtonElement>)=>{
      if(disabled||!event.isPrimary||event.button!==0)return;
      suppressClick.current=false;
      if(docked&&!grouped)return;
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
        // Touch gestures inside another modal do not always produce a browser
        // compatibility click. Complete the tap on the real pointer release.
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
  const buttonStyle:React.CSSProperties={flex:docked?'0 0 auto':1,width:docked?(split?44:slotWidth):undefined,minWidth:0,height:docked?44:'100%',padding:0,display:'flex',alignItems:'center',justifyContent:'center',background:'var(--press-background, transparent)',border:0,borderRadius:7,cursor:docked&&!grouped?'pointer':'grab',touchAction:'none',userSelect:'none'};
  const reportButtonStyle=docked?{...buttonStyle,width:DOCKED_REPORT_BUTTON_WIDTH}:buttonStyle;
  const reportControls=<>
    {grouped&&onToggleFocus&&<button type="button" data-testid="match-focus-button" aria-label={focusButtonLabel(focused)} title={focusButtonLabel(focused)} {...pointerHandlers(()=>toggleFocusFromButton(focused,onToggleFocus))} style={reportButtonStyle}><FocusGlyph focused={focused}/></button>}
    <button type="button" data-testid="bug-report-button" aria-label={bugButtonLabel()} title={bugButtonLabel()} {...pointerHandlers(openBugReport)} style={reportButtonStyle}><BugGlyph/></button>
  </>;
  return host?createPortal(<div ref={control} data-bug-overlay={!docked&&!grouped?true:undefined} data-testid={grouped?'match-floating-controls':undefined} data-match-controls={docked?'docked':grouped?'focused':undefined} dir="ltr"
    style={{position:'absolute',top:0,left:0,width:controlWidth,height:controlHeight,boxSizing:'border-box',display:'flex',background:'#171c2a',border:'1px solid #3b4760',borderRadius:8,pointerEvents:'auto',zIndex:2147483647}}>
    {docked&&onMenuPress&&<button type="button" data-testid="match-menu-button" aria-label={(menuLabel??copyText('Match menu'))} title={(menuLabel??copyText('Match menu'))} aria-expanded={menuExpanded} {...pointerHandlers(onMenuPress)} style={buttonStyle}><MenuGlyph/></button>}
    {buttons.map((control,index)=><button key={control.id} type="button" data-testid={control.id} aria-label={control.label} title={control.label} aria-busy={control.busy} disabled={control.disabled}
      {...pointerHandlers(()=>{recordDiagnosticEvent('press',{label:control.label});control.onPress();},control.disabled)} style={{...buttonStyle,...(split?{position:'absolute' as const,top:45,left:index*44}:{}),opacity:control.disabled?.35:1,cursor:control.disabled?'default':'grab'}}>{control.busy?<LoadingSpinner decorative color="#eef0f5"/>:<HistoryGlyph kind={control.kind}/>}</button>)}
    {docked&&(matchStatus||matchClock)&&<div style={{flex:1,alignSelf:'center',...(split?{position:'absolute',left:220,right:0,top:47}:{}),minWidth:0,marginInline:6,textAlign:'right'}}>
      {matchStatus&&<span data-testid="history-status" aria-live="polite" title={matchStatus} dir="auto" style={{fontSize:14,fontWeight:600,lineHeight:'18px',color:'#d7e0ed',display:'-webkit-box',WebkitLineClamp:matchClock?1:2,WebkitBoxOrient:'vertical',overflow:'hidden',overflowWrap:'anywhere'}}>{matchStatus}</span>}
      {matchClock}
    </div>}
    {docked?toolbarLinks?.(reportControls):reportControls}
  </div>,host):null;
}
