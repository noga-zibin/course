import type {ReactNode} from 'react';
import {copyText} from '../platform/i18n';
import {setBugPosition} from './bugPosition';
import type {MatchHistoryControls} from './matchHistory';
export type BugButtonProps={
  toolbarLinks:(reportControls:ReactNode)=>ReactNode;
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
export const focusButtonLabel=(focused:boolean)=>copyText(focused?'Exit full screen':'Full screen');
export function toggleFocusFromButton(focused:boolean,onToggleFocus:()=>void) {
  if(!focused)setBugPosition({x:0,y:0});
  onToggleFocus();
}
let open=()=>{};
export const bugButtonLabel=()=>copyText('Report a bug or request a feature');
export function configureBugControl(callback:()=>void) {open=callback;return()=>{if(open===callback)open=()=>{};};}
export function openBugReport(){open();}
