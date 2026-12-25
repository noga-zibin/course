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
      press:props.onPress,disabled:props.disabled};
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
  useLayoutEffect(()=>{
    const item={keys:[props.accessibilityLabel],fill:props.onChangeText,value:props.value};
    registry.add(item);
    return ()=>registry.delete(item);
  });
  return <TextInput {...props}/>;
}
export const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
export function registered(key,value){
  return Array.from(registry).some(item=>item.keys.includes(key)&&(value===undefined||item.value===value));
}
export function buttonReady(key,disabled=false){
  return Array.from(registry).some(item=>item.keys.includes(key)&&typeof item.press==='function'&&
    Boolean(item.disabled)===disabled);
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
export const hasDialog=()=>presented.size>0;
export function ReviewModal({visible,...props}){
  const marker=React.useRef({}).current;
  useLayoutEffect(()=>{
    if(visible&&Platform.OS==='ios'){
      presented.add(marker);
      pending.add(marker);
    }
    return ()=>{pending.delete(marker);presented.delete(marker);};
  },[visible,marker]);
  return <Modal {...props} visible={visible}
    animationType={Platform.OS==='ios'?'none':props.animationType}
    onShow={event=>{pending.delete(marker);props.onShow?.(event);}}/>;
}
export async function waitForDialogs(){
  // A slow simulator can take several seconds to present a newly mounted
  // Store modal. Stop as soon as onShow fires, before any child action.
  for(let attempt=0;pending.size&&attempt<120;attempt++)await delay(100);
  if(pending.size)throw Error('Dialog has not been presented');
}
