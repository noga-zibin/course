import type {Match} from './types';

type Read = (method:'GET', path:string)=>Promise<any>;

export async function latestGroupMatchId(read:Read, room:string, current:()=>boolean):Promise<string|null> {
  const path='/messenger/rooms/'+encodeURIComponent(room)+'/latest-match';
  let before:number|null=null;
  do {
    const page:{match_id:string|null;before:number|null}=await read('GET',path+(before===null?'':'?before='+before));
    if(!current())return null;
    if(page.match_id)return page.match_id;
    if(page.before===null||!Number.isSafeInteger(page.before)||(before!==null&&page.before>=before))return null;
    before=page.before;
  } while(before!==null);
  return null;
}

export function ongoingGroupMatch(match:Match|null|undefined):match is Match {
  return match?.status==='ongoing'&&match.match_kind==='multiplayer';
}
