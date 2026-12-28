import * as deviceStorage from '../platform/storage';
import type { Account } from './types';
import {playerLink, trustedPlayerUrl} from './links';
import {CAMPAIGN_KEY} from '../platform/request-storage-keys';
const LEGACY_INVITER_KEY='game-platform.invited-by.v1';
export {CAMPAIGN_KEY};
export const INVITE_KEY='game-platform.invite-token.v1';
const CHAT_KEY='game-platform.chat-invite.v1';
export const MATCH_KEY='game-platform.invite-match.v1';
type AttributionStorage=Pick<typeof deviceStorage,'getItem'|'setItem'|'removeItem'> & {exclusive?:typeof deviceStorage.exclusive};
export type MatchAttribution={invite_token?:string;invite_match_id?:string;invite_user_code?:string};
const campaignPattern=/^[a-z0-9][a-z0-9-]{0,49}$/;
const identifierPattern=/^[A-Za-z0-9_-]{1,128}$/;
const validIdentifier=(value:string|null):value is string=>!!value&&identifierPattern.test(value);
export const validCampaign=(value:unknown):value is string=>typeof value==='string'&&campaignPattern.test(value);
const knownCredential=(value:string,accounts:readonly Account[])=>accounts.some(account=>account.password===value);
// The app login fragment is scoped to this browser tab and is never written to
// browser storage, where it could affect a subsequent, unrelated signup.
export function appLoginAttribution(raw:string,base:string,accounts:readonly Account[]):MatchAttribution|null {
  const url=trustedPlayerUrl(raw,base);
  if(!url||url.protocol==='buildplay:'||!['/auth/app-login','/portal'].includes(url.pathname))return null;
  const fragment=new URLSearchParams(url.hash.slice(1));
  const session=fragment.get('app-login');
  if(!session||!/^[A-Za-z0-9_-]{43,128}$/.test(session))return null;
  const invite=fragment.get('invite'),match=fragment.get('match');
  if(validIdentifier(invite)&&!knownCredential(invite,accounts))return {invite_token:invite};
  if(validIdentifier(match)&&!knownCredential(match,accounts))return {invite_match_id:match};
  const code=fragment.get('user');
  return code && /^[a-z]{4,128}$/.test(code) && !knownCredential(code,accounts) ? {invite_user_code:code} : null;
}
export async function purgePersonalAttribution(storage:AttributionStorage=deviceStorage):Promise<void>{try{await storage.removeItem(LEGACY_INVITER_KEY);}catch{}}
export async function rememberUrlAttribution(raw:string,base:string,accounts:readonly Account[]=[],storage:AttributionStorage=deviceStorage):Promise<void> {
  await purgePersonalAttribution(storage);
  const url=trustedPlayerUrl(raw,base);if(!url)return;
  const hash=new URLSearchParams(url.hash.slice(1)),query=url.searchParams;
  const campaign=query.get('campaign')||hash.get('campaign');
  let target=playerLink(raw,base);
  if(!target||!['invite','match','user'].includes(target.kind)){
    const next=query.get('next'),nextUrl=next?trustedPlayerUrl(next,base):null;
    if(nextUrl)target=playerLink(nextUrl.href,base);
  }
  const campaignToSave=validCampaign(campaign)&&!knownCredential(campaign,accounts)?campaign:null;
  const targetToSave=target&&(target.kind==='invite'||target.kind==='match'||target.kind==='user')
    &&validIdentifier(target.id)&&!knownCredential(target.id,accounts)?target:null;
  // Native account writes share this lock. Plain links have nothing to record.
  if(!campaignToSave&&!targetToSave)return;
  const remember=async()=>{
    if(campaignToSave&&!validCampaign(await storage.getItem(CAMPAIGN_KEY)))await storage.setItem(CAMPAIGN_KEY,campaignToSave);
    // Match links and invite codes identify one latest target, independent of
    // campaign attribution, and survive navigation until authentication.
    if(targetToSave){
      const key=targetToSave.kind==='invite'?INVITE_KEY:targetToSave.kind==='match'?MATCH_KEY:CHAT_KEY;
      for(const other of [INVITE_KEY,MATCH_KEY,CHAT_KEY])if(other!==key)await storage.removeItem(other);
      await storage.setItem(key,targetToSave.id);
    }
  };
  try {if(storage.exclusive)await storage.exclusive('url-attribution',remember);else await remember();}catch{/* Denied storage must not prevent login or opening a match. */}
}
export async function readCampaignCode(storage:AttributionStorage=deviceStorage):Promise<string|null> {try{const code=await storage.getItem(CAMPAIGN_KEY);return validCampaign(code)?code:null;}catch{return null;}}
export async function newAccountAttribution(accounts:readonly Account[]=[],storage:AttributionStorage=deviceStorage):Promise<MatchAttribution> {
  await purgePersonalAttribution(storage);
  try {
    const [invite,match,code]=await Promise.all([INVITE_KEY,MATCH_KEY,CHAT_KEY].map(key=>storage.getItem(key)));
    if(validIdentifier(invite)&&!knownCredential(invite,accounts))return {invite_token:invite};
    if(code&&/^[a-z]{4,128}$/.test(code)&&!knownCredential(code,accounts))return {invite_user_code:code};
    return validIdentifier(match)&&!knownCredential(match,accounts)?{invite_match_id:match}:{};
  }catch{return {};}
}
export async function forgetMatchAttribution(storage:AttributionStorage=deviceStorage):Promise<void>{await Promise.all([purgePersonalAttribution(storage),storage.removeItem(CHAT_KEY).catch(()=>{}),storage.removeItem(INVITE_KEY).catch(()=>{}),storage.removeItem(MATCH_KEY).catch(()=>{})]);}
