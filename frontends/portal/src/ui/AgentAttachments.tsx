import React,{useState} from 'react';
import {View} from 'react-native';
import {randomUUID} from 'expo-crypto';
import {readAttachment} from '../platform/attachment-data';
import type {DraftItem} from '../platform/chat-share-types';
import {copyText} from '../platform/i18n';
import {AttachmentPicker} from './AttachmentPicker';
import {ChatAttachment} from './ChatAttachment';
import {Button,Copy,Row} from './components';

const maxBytes = 2_500_000;
const maxFiles = 3;
const imageTypes = ['image/jpeg', 'image/png', 'image/gif', 'image/webp'];
const typesByExtension: Record<string,string> = {
  jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', gif: 'image/gif', webp: 'image/webp',
  pdf: 'application/pdf', txt: 'text/plain', log: 'text/plain', md: 'text/plain',
  csv: 'text/plain', json: 'text/plain', xml: 'text/plain', yaml: 'text/plain', yml: 'text/plain',
};
const supportedFileTypes = 'Choose a JPEG, PNG, GIF, WebP, PDF, or UTF-8 text file.';
export type AttachmentInfo = {name: string; mime: string};
export type AgentFile = AttachmentInfo & {data: string};

function fileType(item: Omit<DraftItem,'id'>, fallback = '') {
  const mime = (item.mime || fallback).toLowerCase().split(';')[0];
  if (imageTypes.includes(mime) || mime === 'application/pdf') return mime;
  if (mime.startsWith('text/') || mime === 'application/json') return 'text/plain';
  return typesByExtension[item.name?.split('.').at(-1)?.toLowerCase() || ''];
}

export function useAgentAttachments() {
  const [items,setItems] = useState<DraftItem[]>([]);
  const add = (files: Omit<DraftItem,'id'>[]) => {
    if (files.length + items.length > maxFiles) throw new Error(copyText('Choose up to three attachments.'));
    if ([...items,...files].reduce((size,item)=>size+(item.size || 0),0) > maxBytes) {
      throw new Error(copyText('Choose attachments of 2.5 MB or less in total.'));
    }
    if (files.some(file=>!fileType(file) && (file.mime || file.name?.includes('.')))) {
      throw new Error(copyText(supportedFileTypes));
    }
    setItems(current=>[...current,...files.map(file=>({...file,id:randomUUID()}))]);
  };
  const read = async (): Promise<AgentFile[]> => {
    const files: AgentFile[] = [];
    let remaining = maxBytes;
    for (const item of items) {
      const file = await readAttachment(item,remaining);
      remaining -= file.size;
      const mime = fileType(item,file.mime);
      if (!mime) throw new Error(copyText(supportedFileTypes));
      const name = (item.name || 'Attachment').replace(/[/\\\x00-\x1f\x7f]/g,'_').trim().slice(0,200) || 'Attachment';
      files.push({name,mime,data:file.data});
    }
    return files;
  };
  return {items,add,read,clear:()=>setItems([]),remove:(id:string)=>setItems(current=>current.filter(item=>item.id!==id))};
}

export type AttachmentDraft = ReturnType<typeof useAgentAttachments>;

export function AgentAttachmentButton({draft,disabled}:{draft:AttachmentDraft;disabled?:boolean}) {
  return <AttachmentPicker disabled={disabled} photosOnly onPick={draft.add}/>;
}

export function AgentAttachmentDrafts({draft,disabled}:{draft:AttachmentDraft;disabled?:boolean}) {
  return draft.items.length ? <Row>{draft.items.map(item=>
    <Row key={item.id} style={{flexShrink:1}}>
      <Copy small numberOfLines={1} style={{maxWidth:190}}>{item.name}</Copy>
      <Button compact secondary disabled={disabled} label={copyText('Remove {v0}',{v0:item.name || 'Attachment'})}
        onPress={()=>draft.remove(item.id)}>×</Button>
    </Row>)}</Row> : null;
}

export function AgentAttachmentHistory({baseUrl,path,files}:{baseUrl:string;path:string;files?:AttachmentInfo[]}) {
  if (!files?.length) return null;
  return <View style={{gap:6}}>{files.map((file,index)=>
    <ChatAttachment key={index} url={baseUrl+path+'/'+index} name={file.name}
      kind={imageTypes.includes(file.mime)?'photo':'file'}/>)}</View>;
}
