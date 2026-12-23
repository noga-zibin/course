import React,{useCallback,useEffect,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import {Button,Row,Title,colors} from './components';
import {copyText} from '../platform/i18n';

/** A true browser modal also covers fullscreen content and any previously
 * opened native dialog. */
export function BugReportDialog({visible,title,children,onClose}: {visible:boolean;title:string;children:(dismiss:()=>void)=>React.ReactNode;onClose:()=>void;wide?:boolean}) {
  const [host,setHost]=useState<HTMLDialogElement|null>(null);
  const close=useRef(onClose);close.current=onClose;
  const dismiss=useCallback((node:HTMLDialogElement)=>{
    // Release the browser's modal layer before the same action can navigate.
    if(node.open)node.close();
    close.current();
  },[]);
  useEffect(()=>{
    const node=document.createElement('dialog');node.setAttribute('aria-label',title);node.setAttribute('data-bug-report-dialog','true');
    Object.assign(node.style,{color:colors.text,position:'fixed',inset:'0',margin:'auto',padding:'22px',width:'min(760px, calc(100vw - 36px))',maxWidth:'calc(100vw - 36px)',maxHeight:'90dvh',boxSizing:'border-box',background:colors.surface,border:`1px solid ${colors.border}`,borderRadius:'16px',zIndex:'2147483646',overflow:'auto'});
    const css=document.createElement('style');css.textContent='dialog[data-bug-report-dialog]::backdrop{background:#050915bb}';document.head.appendChild(css);
    const cancel=(event:Event)=>{event.preventDefault();dismiss(node);};node.addEventListener('cancel',cancel);document.body.appendChild(node);setHost(node);
    // Close on keyup so the same Escape cannot also dismiss the Portal dialog below.
    const keepOpenUntilKeyUp=(event:KeyboardEvent)=>{if(event.key==='Escape')event.preventDefault();};
    const escape=(event:KeyboardEvent)=>{
      if(event.key!=='Escape')return;
      event.stopPropagation();
      dismiss(node);
    };
    node.addEventListener('keydown',keepOpenUntilKeyUp);
    node.addEventListener('keyup',escape);
    const onBackdrop=(event:MouseEvent)=>{
      const bounds=node.getBoundingClientRect();
      return event.target===node&&(event.clientX<bounds.left||event.clientX>=bounds.right||event.clientY<bounds.top||event.clientY>=bounds.bottom);
    };
    let startedOutside=false;
    const pointerDown=(event:PointerEvent)=>{startedOutside=onBackdrop(event);};
    const click=(event:MouseEvent)=>{if(startedOutside&&onBackdrop(event))dismiss(node);startedOutside=false;};
    node.addEventListener('pointerdown',pointerDown);
    node.addEventListener('click',click);
    return()=>{
      node.removeEventListener('pointerdown',pointerDown);
      node.removeEventListener('click',click);
      node.removeEventListener('cancel',cancel);
      node.removeEventListener('keydown',keepOpenUntilKeyUp);
      node.removeEventListener('keyup',escape);
      node.remove();css.remove();
    };
  },[dismiss]);
  useEffect(()=>{if(!host)return;host.setAttribute('aria-label',title);if(visible){const parent=document.fullscreenElement||document.body;if(host.parentElement!==parent)parent.appendChild(host);if(!host.open)host.showModal();}else if(host.open)host.close();},[host,visible,title]);
  return host&&visible?createPortal(
    <div style={{display:'flex',flexDirection:'column',gap:14,maxHeight:'calc(90dvh - 46px)'}}>
      <Row style={{justifyContent:'space-between',flexWrap:'nowrap'}}>
        <div style={{flex:1,minWidth:0}}><Title small>{title}</Title></div>
        <Button compact secondary label={copyText('Close dialog')} onPress={()=>dismiss(host)}>×</Button>
      </Row>
      {children(()=>dismiss(host))}
    </div>,host):null;
}
