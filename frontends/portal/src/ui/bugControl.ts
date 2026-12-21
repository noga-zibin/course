import type {ReactNode} from 'react';
import {copyText} from '../platform/i18n';
import {setBugPosition} from './bugPosition';
import type {MatchHistoryControls} from './matchHistory';
export type BugButtonProps={
  toolbarLinks:(reportControls:ReactNode,safeWidth:number)=>ReactNode;
  menuLabel?:string;
  menuCount?:number;
  onMenuPress?:()=>void;
  menuExpanded?:boolean;
  history?:MatchHistoryControls;
  matchStatus?:string;
  compactTurnNames?:string;
  matchClock?:ReactNode;
  focused?:boolean;
  onToggleFocus?:()=>void;
};
// In a split dock, five 44px replay buttons and the side margins share
// the second row with the status. Budget about 8px per character at 14px.
// Without a clock we can use three 14px lines within the same 44px row.
export function needsThirdStatusLine(width:number, text:string|undefined) {
  return (text?.length??0)*8 > 2*(width-236);
}
export const focusButtonLabel=(focused:boolean)=>copyText(focused?'Exit full screen':'Full screen');
export function toggleFocusFromButton(focused:boolean,onToggleFocus:()=>void) {
  if(!focused)setBugPosition({x:0,y:0});
  onToggleFocus();
}
let open=()=>{};
export const bugButtonLabel=()=>copyText('Report a bug or request a feature');
export function configureBugControl(callback:()=>void) {open=callback;return()=>{if(open===callback)open=()=>{};};}
export function openBugReport(){open();}
