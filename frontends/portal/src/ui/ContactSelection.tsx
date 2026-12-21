import {PageBoundary} from './PagedScrollView';
import React,{useMemo,useState} from 'react';
import {Pressable,Text,View} from 'react-native';
import type {PhoneContact} from '../platform/contact-book';
import {copyText} from '../platform/i18n';
import {Button,Copy,Dialog,Field,Row,colors} from './components';

type Props = {
  rows:PhoneContact[];
  busy:boolean;
  close:()=>void;
  save:(book:PhoneContact[])=>Promise<void>;
};

export function ContactSelection({rows,busy,close,save}:Props) {
  const allContacts=()=>new Set(rows.keys());
  const [selected,setSelected]=useState(allContacts);
  const allSelected=rows.length>0 && selected.size===rows.length;
  const [query,setQuery]=useState('');
  const [limit,setLimit]=useState(25);
  const matches=useMemo(()=>{
    const term=query.trim().toLowerCase();
    return rows.map((row,index)=>({row,index})).filter(({row})=>
      !term || [row.name,...row.identifiers].some(value=>value.toLowerCase().includes(term)));
  },[rows,query]);
  function toggle(index:number){
    setSelected(previous=>{
      const next=new Set(previous);
      if(next.has(index))next.delete(index);
      else next.add(index);
      return next;
    });
  }
  return <Dialog visible title={copyText('Choose contacts')} onClose={busy?undefined:close}>
    <Copy small>{copyText('Only selected contacts will be saved. No invitations will be sent.')}</Copy>
    {rows.length===0?<Copy>{copyText('No contacts with an email or phone number found.')}</Copy>:<>
      <Field label={copyText('Search contacts')} value={query} autoCorrect={false} autoCapitalize="none"
        onChangeText={text=>{setQuery(text);setLimit(25);}}/>
      <Row>
        {!query.trim()&&<Button compact secondary disabled={busy||allSelected} onPress={()=>setSelected(allContacts())}>
          {copyText('Select all ({count})',{count:rows.length})}
        </Button>}
        <Button compact secondary disabled={busy||!selected.size} onPress={()=>setSelected(new Set<number>())}>{copyText('Clear selection')}</Button>
      </Row>
      <Button disabled={busy||!selected.size} onPress={()=>save(rows.filter((_,i)=>selected.has(i)))}>
        {copyText(allSelected?'Import all ({count})':'Import selected ({count})',{count:selected.size})}
      </Button>
      {matches.length===0&&<Copy muted accessibilityLiveRegion="polite">{copyText('No items found.')}</Copy>}
      {/* Contact details must never become diagnostic button labels or translation keys. */}
      {matches.slice(0,limit).map(({row,index})=>
        <Pressable key={index} accessibilityRole="checkbox" aria-checked={selected.has(index)} accessibilityState={{checked:selected.has(index)}}
          disabled={busy} onPress={()=>toggle(index)} style={{flexDirection:'row',paddingVertical:12,gap:12}}>
          <Text style={{color:colors.accent,fontSize:20}}>{selected.has(index)?'☑':'☐'}</Text>
          <View style={{flex:1}}>
            {!!row.name&&<Text style={{color:colors.text,fontWeight:'600'}}>{row.name}</Text>}
            <Text style={{color:colors.muted}}>{row.identifiers.join(' · ')}</Text>
          </View>
        </Pressable>)}
      {matches.length>limit&&<PageBoundary key={limit} load={()=>setLimit(limit+12)}><Button secondary onPress={()=>setLimit(n=>n+25)}>{copyText('Show more')}</Button></PageBoundary>}
    </>}
    <Button secondary disabled={busy} onPress={close}>{copyText('Cancel')}</Button>
  </Dialog>;
}
