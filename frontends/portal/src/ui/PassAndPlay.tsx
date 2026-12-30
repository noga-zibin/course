import React,{useLayoutEffect,useRef,useState} from 'react';
import {Platform,useWindowDimensions,type TextInputInstance} from 'react-native';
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

export function PassAndPlayNames({players,displayName,pending,onClose,onStart,shown=true}: NameFormProps & {shown?: boolean}) {
  const labels=Array.from({length:players},(_,index)=>copyText('Player {v0}',{v0:index+1}));
  const [defaults]=useState(()=>labels.map((label,index)=>index===0?displayName?.trim()||label:label));
  const [names,setNames]=useState(defaults);
  const fields=useRef<(TextInputInstance|null)[]>([]);
  useLayoutEffect(()=>{
    if(!shown)return;
    const second=fields.current[1];
    second?.focus();
    // Web focus scrolls just the input into view. Include its field label
    // when the landscape viewport is only tall enough for one player.
    if(Platform.OS==='web'&&second instanceof HTMLElement){
      second.parentElement?.scrollIntoView({block:'nearest'});
    }
  },[shown]);

  // iOS applies selectTextOnFocus during programmatic focus. Also select when players tap into a field.
  return <>
    {labels.map((label,index)=><Field key={index} label={label} value={names[index]} ref={input=>{fields.current[index]=input;}}
      placeholder={defaults[index]} maxLength={200} editable={!pending} selectTextOnFocus
      onFocus={Platform.OS==='ios'?()=>fields.current[index]?.setSelection(0,names[index].length):undefined}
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
  const {height}=useWindowDimensions();
  const [error,setError]=useState('');
  const [shown,setShown]=useState(false);
  const start=(names:string[])=>perform(async()=>{
    setError('');
    try {await props.onStart(names);}
    catch(error) {setError(visibleErrorMessage(error)??'');}
  });
  return <Dialog visible title={copyText('Pass and play')} onClose={pending?undefined:props.onClose}
    onShow={()=>setShown(true)} avoidKeyboard compact={Platform.OS==='web'&&height<440}>
    <PassAndPlayNames {...props} pending={pending} onStart={start} shown={shown}/>
    {error&&<Notice error>{error}</Notice>}
  </Dialog>;
}
