import * as storage from '../platform/storage';
import {isOnline} from '../platform/connectivity';
import {readLocalUiTest} from '../platform/legacy';
import {PortalApi} from './api';
import {requestId} from './random-id';
import type {Account} from './types';

export type BugReportBody = {
  text: string;
  screenshot: string | null;
  diagnostics: Record<string, unknown>;
  automatic?: boolean;
  build?: boolean;
};
type Receipt = {id?: string; status: string};
type SendReport = (body: BugReportBody, id: string) => Promise<Receipt>;
type Review = {
  ask:()=>Promise<boolean|null>;
  current:()=>boolean;
  telemetry:(issue:{kind:string;message:string})=>void;
};
type Outbox = {
  decision(scope:string):Promise<string|null>;
  setDecision(scope:string,allow:boolean):Promise<string>;
  submit(scope: string, body: BugReportBody, send: SendReport, review?:Review): Promise<Receipt | null>;
  flush(senderFor: (scope: string) => SendReport | undefined, immediate?: boolean, isCurrent?: () => boolean): Promise<void>;
};
const {createOutbox} = require('../../../../static/shared/bug-report-outbox.js');
type Listener = (scope:string, allowed:boolean)=>void;
const listeners = new Set<Listener>();
export function observeAutomaticChoice(listener:Listener){
  listeners.add(listener);
  return ()=>{listeners.delete(listener);};
}
const notify:Listener = (scope,allowed)=>listeners.forEach(listener=>listener(scope,allowed));
const outbox: Outbox = createOutbox(storage, (run: () => Promise<unknown>) => storage.exclusive('bug-reports', run), requestId, isOnline, notify);

export const reportScope=(base:string,id?:string)=>JSON.stringify([base,id??null]);
export const automaticChoice=async(scope:string)=>{
  const value=await outbox.decision(scope);
  return value===null?null:value!=='deny';
};
export const changeAutomaticChoice=(scope:string,allow:boolean)=>outbox.setDecision(scope,allow);

export function portalBugReports(base: string, account: Account | null, locale: string) {
  const scopeFor = (owner: Account | null) => reportScope(base,owner?.id);
  const api = new PortalApi(base, () => locale, (url, options) => fetch(url, {...options, credentials: 'omit'}));
  const sendFor = (owner: Account | null): SendReport =>
    (body, id) => api.request('POST', '/bug-reports', body, owner, id);
  return {
    async submit(body: BugReportBody, review?:Review) {
      if (!base || readLocalUiTest()) throw new Error('Bug reporting is unavailable in this session.');
      return outbox.submit(scopeFor(account), body, sendFor(account), review);
    },
    flush(accounts: readonly Account[], immediate: boolean, isCurrent: () => boolean) {
      const senders = new Map(accounts.map(owner => [scopeFor(owner), sendFor(owner)]));
      senders.set(scopeFor(null), sendFor(null));
      if (account) senders.set(scopeFor(account), sendFor(account));
      return outbox.flush(scope => senders.get(scope), immediate, isCurrent);
    },
  };
}
