import {copyText} from '../platform/i18n';
import React,{useRef} from 'react';
import {View} from 'react-native';
import type {AttachmentPickerProps} from './AttachmentPicker';
import {Button,usePendingAction} from './components';
import {useApp} from './context';

export function AttachmentPicker({onPick,disabled,action:sharedAction}:AttachmentPickerProps){
  const {run}=useApp();
  const input=useRef<HTMLInputElement>(null);
  const localAction=usePendingAction();
  const action=sharedAction??localAction;
  const unavailable=disabled||action.pending;
  return <View>
    <Button secondary compact label={copyText('Add attachment')} disabled={unavailable}
      onPress={()=>input.current?.click()}>+</Button>
    <input ref={input} type="file" hidden multiple disabled={unavailable} onChange={event=>{
      const files=Array.from(event.currentTarget.files??[]);
      event.currentTarget.value='';
      if(!files.length)return;
      void action.perform(()=>run(async()=>{
        await onPick(files.map(file=>({file,name:file.name,mime:file.type,size:file.size})));
      }));
    }}/>
  </View>;
}
