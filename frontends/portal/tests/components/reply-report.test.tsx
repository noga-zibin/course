import React from 'react';
import {expect,jest,test} from '@jest/globals';
import {fireEvent,render,screen} from '@testing-library/react-native';
import {ReplyReport} from '../../src/ui/ReplyReport';

jest.mock('../../src/platform/storage',()=>({}));

test('a player can cancel, confirm and retry a report for just the selected reply',async()=>{
  const send=jest.fn(async (_body:unknown)=>({queued:true})).mockRejectedValueOnce(new Error('offline'));
  await render(<><ReplyReport reference="first" send={send}/><ReplyReport reference="second" send={send}/></>);
  const press=async(name:string)=>fireEvent.press(screen.getByRole('button',{name}));
  await fireEvent.press(screen.getAllByRole('button',{name:'Report this reply'})[1]);
  await press('Cancel');
  expect(send).not.toHaveBeenCalled();
  await fireEvent.press(screen.getAllByRole('button',{name:'Report this reply'})[1]);
  await press('Send report');
  expect(await screen.findByText('Delivery could not be confirmed. Try again.')).toBeTruthy();
  await press('Send report');
  expect(await screen.findByText('Report queued for review.')).toBeTruthy();
  expect(send).toHaveBeenCalledTimes(2);
  for(const [body] of send.mock.calls){
    expect(body).toEqual({kind:'agent',reference:'second',category:'inappropriate-content'});
  }
  expect(screen.getAllByRole('button',{name:'Report this reply'})).toHaveLength(1);
});
