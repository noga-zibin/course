import * as storage from '../platform/storage';
import {playerLink} from './links';
import {requestId} from './random-id';
import {visitorId} from './visitor';

const recordedVisitKey = 'buildplay.website-visit.v1';
const taggedSources = new Map([
  ['google','google_search'], ['google_ads','google_ads'], ['bing','bing'],
  ['duckduckgo','duckduckgo'], ['yahoo','yahoo'], ['facebook','facebook'], ['fb','facebook'],
  ['instagram','instagram'], ['ig','instagram'], ['meta','meta'], ['reddit','reddit'],
  ['youtube','youtube'], ['tiktok','tiktok'], ['linkedin','linkedin'], ['twitter','x'], ['x','x'],
]);

function fromDomain(host: string) {
  if (/^(?:(?:www|search)\.)?google\.(com|[a-z]{2}|co\.[a-z]{2}|com\.[a-z]{2})$/.test(host)) return 'google_search';
  if (/(^|\.)(facebook\.com|fb\.com|fb\.me)$/.test(host)) return 'facebook';
  if (/(^|\.)(twitter\.com|x\.com|t\.co)$/.test(host)) return 'x';
  if (/(^|\.)(youtu\.be|youtube\.com)$/.test(host)) return 'youtube';
  if (/(^|\.)(reddit\.com|redd\.it)$/.test(host)) return 'reddit';
  return /(?:^|\.)(instagram|bing|duckduckgo|yahoo|tiktok|linkedin)\.com$/.exec(host)?.[1];
}

export function websiteSource(url: URL, referrer: string) {
  const params = url.searchParams;
  const tag = params.get('utm_source')?.trim().toLowerCase();
  const tagged = tag && (taggedSources.get(tag) || fromDomain(tag));
  const source = tagged || (tag ? 'other_campaign' : undefined);
  const googleClick = ['gclid','gbraid','wbraid'].some(key => params.has(key));
  if (source === 'google_search' && (googleClick || /^(cpc|ppc|paid|paid[-_]?search)$/i.test(params.get('utm_medium') ?? ''))) return 'google_ads';
  if (source) return source;
  if (googleClick) return 'google_ads';
  if (params.has('msclkid')) return 'bing';
  if (params.has('utm_medium') || params.has('utm_campaign')) return 'other_campaign';
  try {
    const from = new URL(referrer);
    if (from.origin !== url.origin && /^https?:$/.test(from.protocol)) {
      const known = fromDomain(from.hostname);
      if (known) return known;
      if (!params.has('campaign') && !params.has('fbclid')) return 'other_referral';
    }
  } catch { /* Browsers may omit the referrer. */ }
  if (params.has('fbclid')) return 'meta';
  if (params.has('campaign')) return 'campaign_link';
  const link = playerLink(url.href, url.origin);
  return link && ['invite','match','user','rematch','friend'].includes(link.kind) ? 'shared_link' : 'direct';
}

// Never forward an href, fragment, ad click ID or login return URL.
export function webPlacement(url: URL, origin: string, referrer: string): string | undefined {
  if (url.origin !== origin || url.username || url.password) return;
  const path = url.pathname.replace(/\/$/, '') || '/';
  if (path !== '/' && path !== '/portal' && !/^\/(game|tournament|community)\/[a-z0-9_-]+(\/\d+)?$/.test(path)) return;
  const fields = new URLSearchParams({path});
  const params = url.searchParams;
  const campaign = params.get('utm_campaign');
  if (campaign && ['multiplayer_game_promotion','tournament_promotion','community_match_promotion'].includes(campaign)) {
    for (const key of ['utm_source','utm_medium','utm_campaign','utm_id','utm_content','facebook_group']) {
      const value = params.get(key)?.trim();
      if (value && Array.from(value).length <= 120 && !/[\p{Cc}\p{Cf}@?#=]/u.test(value) && !value.includes('://'))
        fields.set(key, value);
    }
  } else if (!campaign && !params.has('utm_source') && path !== '/' && path !== '/portal') {
    // A directory can strip the tags. Keep this weaker evidence separate.
    try {
      const from = new URL(referrer);
      if (!/^https?:$/.test(from.protocol) || from.origin === origin || from.username || from.password ||
          /(^|\.)buildplay\.fun$/.test(from.hostname) || !/^[a-z0-9.-]+\.[a-z]{2,}$/.test(from.hostname)) return;
      fields.set('referrer_host', from.hostname);
    } catch { return; }
  } else return;
  const encoded = fields.toString();
  return encoded.length <= 4096 ? encoded : undefined;
}

export async function recordWebsiteVisit(source: string, placement?: string) {
  const id = await visitorId();
  if (await storage.getItem(recordedVisitKey).catch(() => null) === id) return;
  const response = await fetch('/analytics/website-visit', {
    method: 'POST', keepalive: true, referrerPolicy: 'no-referrer',
    headers: {'X-Visitor-Id': id, 'X-Web-Visit-Source': source, ...(placement ? {'X-Web-Placement': placement} : {})},
  });
  if (response.ok) await storage.setItem(recordedVisitKey, id);
}

// Keep the identifier in this tab only, until the visitor makes a choice.
// The browser retains only a deadline so a returning player can opt out.
const choiceKey='buildplay.ad-measurement-until.v1';
const clickKeys=['gclid','gbraid','wbraid'];
let offer:ReturnType<typeof adClick>;
const privacySignal=()=>!!(navigator as Navigator & {globalPrivacyControl?:boolean}).globalPrivacyControl;

export function adClick(url:URL) {
  const campaign=url.searchParams.get('campaign')??'';
  if(!/^bp-niche-[a-z0-9-]{1,41}$/.test(campaign))return;
  for(const kind of clickKeys){
    const click=url.searchParams.get(kind);
    if(click&&/^[a-zA-Z0-9_-]{8,512}$/.test(click))return {campaign,kind,click};
  }
}

export function beginAdVisit(url:URL,eligible:boolean){
  const candidate=eligible&&!privacySignal()?adClick(url):undefined;
  if(candidate){
    offer=candidate;
    setTimeout(()=>{if(offer===candidate)offer=undefined;},30*60*1000);
  }
  if(clickKeys.some(key=>url.searchParams.has(key))&&location.href===url.href){
    for(const key of clickKeys)url.searchParams.delete(key);
    try{history.replaceState(history.state,'',url.href);}catch{/* Navigation may already be in progress. */}
  }
  if(privacySignal())void adAllowed().then(allowed=>allowed?setAdAllowed(false):undefined).catch(()=>{});
}

async function independentDeadlines(){
  return (await storage.keys()).filter(key=>key.startsWith(choiceKey+'.'));
}

export async function adAllowed(){
  try{
    if(Number(await storage.getItem(choiceKey))>Date.now())return true;
    for(const key of await independentDeadlines()){
      if(Number(await storage.getItem(key))>Date.now())return true;
    }
  }catch{/* Storage may be unavailable. */}
  return false;
}

export function hasAdOffer(){return !!offer&&!privacySignal();}

export async function setAdAllowed(allow:boolean){
  const locks=globalThis.navigator?.locks;
  return locks?locks.request('buildplay-ad-measurement',()=>saveAdChoice(allow,true)):saveAdChoice(allow,false);
}

async function saveAdChoice(allow:boolean,locked:boolean){
  const headers:Record<string,string>={'X-Visitor-Id':await visitorId(),'X-Ad-Choice':allow?'allow':'withdraw'};
  let addedDeadline:string|undefined;
  if(allow){
    if(!offer||privacySignal())throw new Error();
    await recordWebsiteVisit('google_ads');
    if(!offer)throw new Error();
    headers['X-Ad-Kind']=offer.kind;
    headers['X-Ad-Click']=offer.click;
    headers['X-Campaign-Code']=offer.campaign;
    // Reserve the withdrawal control before sending. A stale tab's rejected
    // offer must never remove the deadline for an earlier accepted click.
    // Without Web Locks, another offer can succeed while this one is in
    // flight. Give each request its own deadline so rollback is local.
    if(!locked||!await adAllowed()){
      addedDeadline=locked?choiceKey:choiceKey+'.'+requestId();
      await storage.setItem(addedDeadline,String(Date.now()+7*86400000));
    }
  }
  // Snapshot existing requests without making withdrawal depend on enumeration.
  const withdrawing=allow?[]:[choiceKey,...await independentDeadlines().catch(()=>[])];
  const response=await fetch('/analytics/ad-measurement',{method:'POST',headers,
    keepalive:true,referrerPolicy:'no-referrer',redirect:'error'});
  if(!response.ok){
    if(addedDeadline)await storage.removeItem(addedDeadline);
    throw new Error();
  }
  offer=undefined;
  for(const key of withdrawing)await storage.removeItem(key);
}
