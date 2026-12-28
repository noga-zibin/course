import {ApiError, portalDimensions, type PortalApi} from './api';
import type {AccountRepository} from './repository';
import type {Account, ChatDraft} from './types';

const cacheName='buildplay-pending-chat-files';
const fileKey=(id:string)=>'/portal/pending-chat-files/'+encodeURIComponent(id);

export async function saveChatFile(id:string,file:Blob){
  const cache=await caches.open(cacheName);
  await cache.put(fileKey(id),new Response(file));
}
export async function forgetChatFile(id:string){
  await (await caches.open(cacheName)).delete(fileKey(id));
}
async function deliver(api:PortalApi,account:Account,item:ChatDraft){
  const path='/messenger/rooms/'+encodeURIComponent(item.room);
  if(!item.attachment){
    await api.request('POST',path,{kind:'text',text:item.text,nonce:item.id},account);
    return;
  }
  const saved=await (await caches.open(cacheName)).match(fileKey(item.id));
  if(!saved)throw new ApiError(404,'The saved file is unavailable. Attach it again.');
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),120000);
  try{
    const url=api.baseUrl+path+'/attachments/'+encodeURIComponent(item.id)+'?filename='+encodeURIComponent(item.text);
    const response=await fetch(url,{method:'PUT',signal:controller.signal,body:await saved.blob(),
      headers:{...portalDimensions(),'X-User-Id':account.id,'X-User-Password':account.password,'Content-Type':item.attachment}});
    if(!response.ok)throw new ApiError(response.status,'Could not send attachment ('+response.status+').');
  }finally{clearTimeout(timer);}
}

export async function deliverChatDrafts(api:PortalApi,repository:AccountRepository,account:Account,guard:()=>void){
  await repository.lockMatchSync(account.id,'chat',async()=>{
    const data=await repository.read(account.id);
    for(const item of data.chatDrafts??[]){
      guard();
      if(item.error)continue;
      let failure:string|undefined;
      try{await deliver(api,account,item);}
      catch(error){
        if(!(error instanceof ApiError)||[408,409,425,429].includes(error.status)||error.status>=500)throw error;
        failure=error.message;
      }
      guard();
      await repository.mutate(account.id,current=>{
        guard();
        const draft=current.chatDrafts?.find(row=>row.id===item.id);
        if(!draft)return;
        if(failure)draft.error=failure;
        else current.chatDrafts=current.chatDrafts!.filter(row=>row.id!==item.id);
      });
      if(item.attachment&&!failure)await forgetChatFile(item.id).catch(()=>{});
    }
  });
}
