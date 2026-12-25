import type {ReactNode} from 'react';
import {copyText} from '../platform/i18n';
import type {MatchHistoryControls} from './matchHistory';
export type BugButtonProps={
  toolbarLinks:(reportControls:ReactNode,safeWidth:number)=>ReactNode;
  menuLabel?:string;
  menuCount?:number;
  onMenuPress?:()=>void;
  menuExpanded?:boolean;
  history?:MatchHistoryControls;
  matchStatus?:string;
  matchPending?:ReactNode;
  compactTurnNames?:string;
  matchClock?:ReactNode;
  focused?:boolean;
  onToggleFocus?:()=>void;
};
export function matchDockStatus(
  width: number,
  split: boolean,
  {matchClock, matchStatus, compactTurnNames}: Pick<BugButtonProps, 'matchClock' | 'matchStatus' | 'compactTurnNames'>,
) {
  const timedRow = split && Boolean(matchClock);
  const statusText = split && (timedRow || width < 350) && compactTurnNames
    ? compactTurnNames
    : matchStatus;
  // Five 44px replay buttons and 16px of margins share the split row.
  // At roughly 8px per character, allow a third line when there's no clock.
  const threeLines = split && !matchClock && (statusText?.length ?? 0) * 8 > 2 * (width - 236);
  const lineCount = timedRow ? 2 : matchClock ? 1 : threeLines ? 3 : 2;
  return {timedRow, statusText, threeLines, lineCount};
}
export const focusButtonLabel=(focused:boolean)=>copyText(focused?'Exit full screen':'Full screen');
export type BugReportSource='personal-agent';
let open:(source?:BugReportSource)=>void=()=>{};
export const bugButtonLabel=()=>copyText('Report a bug or request a feature');
export function configureBugControl(callback:typeof open) {open=callback;return()=>{if(open===callback)open=()=>{};};}
export function openBugReport(){open();}
export function openAgentReplyReport(){open('personal-agent');}
