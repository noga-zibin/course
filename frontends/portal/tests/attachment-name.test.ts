import {test} from 'node:test';
import assert from 'node:assert/strict';
import {attachmentName} from '../src/core/attachment-name';

test('native download names retain the title without exposing directories',()=>{
  for(const name of ['tone.wav','קול (1).wav','音声.mp3','File without extension']){
    assert.equal(attachmentName(name),name);
  }
  for(const name of ['..', ' .  .. ', '']){
    assert.equal(attachmentName(name),'Attachment');
  }
  assert.equal(attachmentName('../one\\two%2Fthree?.txt'),'_one_two_2Fthree_.txt');
  assert.equal(attachmentName(' . .draft.wav '),'draft.wav');
  const long=attachmentName('音'.repeat(200)+'.wav');
  assert.equal(long,'音'.repeat(83)+'.wav');
  assert.ok(Buffer.byteLength(long)<=255);
});
