import React from 'react';
import {expect,jest,test} from '@jest/globals';
import {fireEvent,render,screen} from '@testing-library/react-native';
import {Platform} from 'react-native';
import {ChatVideoDialog} from '../../src/ui/ChatVideoDialog.native';

const mockPlayer={replaceAsync:jest.fn(async (_uri:string)=>{}),play:jest.fn()};
const mockSource=jest.fn((_uri:string|null)=>mockPlayer);
jest.mock('expo-video',()=>({
  useVideoPlayer:(uri:string|null)=>mockSource(uri),
  VideoView:({onLayout}:{onLayout:()=>void})=>
    require('react').createElement(require('react-native').View,{testID:'surface',onLayout}),
}));
jest.mock('../../src/ui/components',()=>({
  Dialog:({children,onShow}:{children:React.ReactNode;onShow:()=>void})=>
    require('react').createElement(require('react-native').View,{testID:'dialog',onShow},children),
}));
jest.mock('../../src/platform/i18n',()=>({copyText:(text:string)=>text}));
jest.mock('../../src/ui/context',()=>{
  const run=(task:()=>Promise<void>)=>task();
  return {useApp:()=>({run})};
});

const show=()=>fireEvent(screen.getByTestId('dialog'),'show');
const layout=(height:number)=>fireEvent(screen.getByTestId('surface'),'layout',{
  nativeEvent:{layout:{width:360,height}},
});

// Give a mistakenly scheduled decoder start time to run before asserting.
const paint=()=>new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())));

if(Platform.OS==='android'){
  test.each(['layout','show'])('video waits for a measured, visible dialog when %s arrives first',async first=>{
    jest.clearAllMocks();
    await render(<ChatVideoDialog uri="file:///clip.mp4" onClose={()=>{}}/>);
    expect(mockSource).toHaveBeenCalledWith(null);
    if(first==='layout')await layout(600);
    else {
      await show();
      await layout(0);
    }
    await paint();
    expect(mockPlayer.replaceAsync).not.toHaveBeenCalled();
    expect(mockPlayer.play).not.toHaveBeenCalled();
    if(first==='layout')await show();
    else await layout(600);
    await paint();
    expect(mockPlayer.play).toHaveBeenCalledTimes(1);
    expect(mockPlayer.replaceAsync).toHaveBeenCalledTimes(1);
    expect(mockPlayer.replaceAsync).toHaveBeenCalledWith('file:///clip.mp4');
  });
  test('closing while the video loads prevents late playback',async()=>{
    jest.clearAllMocks();
    let finish!:()=>void;
    const loading=new Promise<void>(resolve=>{finish=resolve;});
    mockPlayer.replaceAsync.mockReturnValueOnce(loading);
    const viewer=await render(<ChatVideoDialog uri="file:///clip.mp4" onClose={()=>{}}/>);
    await show();
    await layout(600);
    await paint();
    expect(mockPlayer.replaceAsync).toHaveBeenCalledTimes(1);
    await viewer.unmount();
    finish();
    await loading;
    expect(mockPlayer.play).not.toHaveBeenCalled();
  });
}else{
  test('iOS video autoplays without waiting for Android surface events',async()=>{
    await render(<ChatVideoDialog uri="file:///clip.mp4" onClose={()=>{}}/>);
    expect(mockSource).toHaveBeenCalledWith('file:///clip.mp4');
    expect(mockPlayer.replaceAsync).not.toHaveBeenCalled();
    expect(mockPlayer.play).toHaveBeenCalledTimes(1);
  });
}
