import React,{useLayoutEffect} from 'react';
import {Pressable,TextInput} from 'react-native';

const registry=new Set();
const text=node=>React.Children.toArray(node).map(child=>React.isValidElement(child)?
  text(child.props.children):typeof child==='string'||typeof child==='number'?String(child):'').join('').trim();

export function ReviewPressable(props){
  useLayoutEffect(()=>{
    const item={keys:[props.testID,props.accessibilityLabel,typeof props.children==='function'?'':text(props.children)],
      press:props.onPress,disabled:props.disabled};
    registry.add(item);
    return ()=>registry.delete(item);
  });
  return <Pressable {...props}/>;
}
export function ReviewInput(props){
  useLayoutEffect(()=>{
    const item={keys:[props.accessibilityLabel],fill:props.onChangeText};
    registry.add(item);
    return ()=>registry.delete(item);
  });
  return <TextInput {...props}/>;
}
export const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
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
