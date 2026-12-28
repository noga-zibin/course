import * as storage from '../platform/storage';
import {playerLink} from './links';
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

export async function recordWebsiteVisit(source: string) {
  const id = await visitorId();
  if (await storage.getItem(recordedVisitKey).catch(() => null) === id) return;
  const response = await fetch('/analytics/website-visit', {
    method: 'POST', keepalive: true, referrerPolicy: 'no-referrer',
    headers: {'X-Visitor-Id': id, 'X-Web-Visit-Source': source},
  });
  if (response.ok) await storage.setItem(recordedVisitKey, id);
}
