import React,{useState} from 'react';
import {copyText,t} from '../platform/i18n';
import {visibleErrorMessage} from '../core/account-scope';
import {Button,Dialog,Field,Notice,Row,usePendingAction} from './components';

type NameFormProps = {
  players: number;
  displayName?: string;
  pending: boolean;
  onClose: () => void;
  onStart: (names: string[]) => Promise<void>;
};

export function PassAndPlayNames({players,displayName,pending,onClose,onStart}: NameFormProps) {
  const labels=Array.from({length:players},(_,index)=>copyText('Player {v0}',{v0:index+1}));
  const [defaults]=useState(()=>labels.map((label,index)=>index===0?displayName?.trim()||label:label));
  const [names,setNames]=useState(defaults);

  return <>
    {labels.map((label,index)=><Field key={index} label={label} value={names[index]}
      placeholder={defaults[index]} maxLength={200} editable={!pending}
      onChangeText={value=>setNames(current=>current.map((name,seat)=>seat===index?value:name))}/>)}
    <Row>
      <Button secondary disabled={pending} onPress={onClose}>{copyText('Cancel')}</Button>
      <Button busy={pending} onPress={()=>onStart(names.map((name,index)=>name.trim()||defaults[index]))}>
        {t('ui.match.start_match',{},'Start match')}
      </Button>
    </Row>
  </>;
}

export function PassAndPlayDialog(props: Omit<NameFormProps,'pending'>) {
  const {pending,perform}=usePendingAction();
  const [error,setError]=useState('');
  const start=(names:string[])=>perform(async()=>{
    setError('');
    try {await props.onStart(names);}
    catch(error) {setError(visibleErrorMessage(error)??'');}
  });
  return <Dialog visible title={copyText('Pass and play')} onClose={pending?undefined:props.onClose} avoidKeyboard>
    <PassAndPlayNames {...props} pending={pending} onStart={start}/>
    {error&&<Notice error>{error}</Notice>}
  </Dialog>;
}
