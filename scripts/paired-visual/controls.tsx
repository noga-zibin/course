import React,{useLayoutEffect} from 'react';
import {Modal,Platform,Pressable,Text,TextInput} from 'react-native';

const registry=new Set();
const text=node=>React.Children.toArray(node).map(child=>React.isValidElement(child)?
  text(child.props.children):typeof child==='string'||typeof child==='number'?String(child):'').join('').trim();

export function ReviewLink(props){
  useLayoutEffect(()=>{
    const item={keys:[text(props.children)],press:props.onPress};
    registry.add(item);
    return ()=>registry.delete(item);
  });
  return <Text {...props}/>;
}
export function ReviewPressable(props){
  useLayoutEffect(()=>{
    const item={keys:[props.testID,props.accessibilityLabel,typeof props.children==='function'?'':text(props.children)],
      testID:props.testID,press:props.onPress,disabled:props.disabled,busy:props.accessibilityState?.busy,
      selected:props.accessibilityState?.selected};
    registry.add(item);
    return ()=>registry.delete(item);
  });
  if(props.testID!=='daily-seed-play')return <Pressable {...props}/>;
  const onLayout=globalThis.reviewDailyChallenge;
  return <Pressable {...props} onLayout={event=>{
    props.onLayout?.(event);
    onLayout?.(event);
  }}/>;
}
export function ReviewInput(props){
  const input=React.useRef(null);
  const observe=globalThis.reviewInviteScroll&&props.keyboardType==='number-pad'&&!props.ref;
  useLayoutEffect(()=>{
    const item={keys:[props.accessibilityLabel],fill:props.onChangeText,value:props.value,input};
    registry.add(item);
    return ()=>registry.delete(item);
  });
  return <TextInput {...props} ref={observe?input:props.ref}/>;
}
export function nativeInput(label){
  return Array.from(registry).find(item=>item.keys.includes(label)&&item.input)?.input.current;
}
export const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
export function registered(key,value){
  return Array.from(registry).some(item=>item.keys.includes(key)&&(value===undefined||item.value===value));
}
export function buttonReady(key,disabled=false,testID?:string){
  return Array.from(registry).some(item=>item.keys.includes(key)&&(testID===undefined||item.testID===testID)&&
    typeof item.press==='function'&&Boolean(item.disabled)===disabled);
}
export function buttonBusy(key){
  return Array.from(registry).some(item=>item.keys.includes(key)&&item.disabled&&item.busy&&typeof item.press==='function');
}
export function buttonSelected(key){
  return Array.from(registry).some(item=>item.keys.includes(key)&&item.selected===true);
}
export async function activate(command){
  const [key,input]=command.split('=');
  for(let attempt=0;attempt<12;attempt++){
    const action=Array.from(registry).reverse().find(item=>!item.disabled && item.keys.some(value=>
      key.endsWith('*')?value?.startsWith(key.slice(0,-1)):value===key));
    if(action){
      if(input!==undefined)action.fill(input);
      else await action.press();
      return;
    }
    await delay(120);
  }
  throw Error('Missing '+key+' among '+Array.from(registry).map(item=>item.keys.filter(Boolean).join('/')).join(', ').slice(0,650));
}

export async function activateMatchCheckboxes(count){
  for(let attempt=0;attempt<12;attempt++){
    const checkboxes=Array.from(registry).filter(item=>item.keys.includes('Select match')&&
      !item.disabled&&typeof item.press==='function');
    if(checkboxes.length===count){
      for(const checkbox of checkboxes)await checkbox.press();
      return;
    }
    await delay(120);
  }
  throw Error('Missing '+count+' match checkboxes');
}

// A mounted Modal can expose working callbacks before UIKit presents it.
// Wait for the actual native presentation and ignore dialogs since unmounted.
const pending = new Set();
const presented = new Set();
export function ReviewModal({visible,...props}){
  const [resetting,setResetting]=React.useState(false);
  const marker=React.useRef({dismiss:()=>setResetting(true)}).current;
  const ios=Platform.OS==='ios';
  useLayoutEffect(()=>{
    if(visible&&ios)pending.add(marker);
    return ()=>{pending.delete(marker);};
  },[visible,ios,marker]);
  useLayoutEffect(()=>()=>{presented.delete(marker);},[marker]);
  return <Modal {...props} visible={visible&&!resetting}
    animationType={ios?'none':props.animationType}
    onShow={event=>{
      pending.delete(marker);
      if(ios)presented.add(marker);
      props.onShow?.(event);
    }}
    onDismiss={()=>{
      presented.delete(marker);
      if(!resetting)props.onDismiss?.();
    }}/>;
}
export async function waitForDialogs(){
  // A slow simulator can take several seconds to present a newly mounted
  // Store modal. Stop as soon as onShow fires, before any child action.
  for(let attempt=0;pending.size&&attempt<120;attempt++)await delay(100);
  if(pending.size)throw Error('Dialog has not been presented');
}

export async function dismissReviewDialogs(){
  // Keep the previous scenario mounted until UIKit has dismissed its dialogs.
  // Unmounting first can leave the old window above the next scenario.
  await waitForDialogs();
  for(const dialog of Array.from(presented).reverse()){
    if(!presented.has(dialog))continue;
    dialog.dismiss();
    for(let attempt=0;presented.has(dialog)&&attempt<120;attempt++)await delay(100);
    if(presented.has(dialog))throw Error('Previous scenario dialog has not been dismissed');
  }
}
