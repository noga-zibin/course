import assert from 'node:assert/strict';
import {test} from 'node:test';
import {drawerItems, presentation} from '../src/core/presentation';

test('remote order supports partial lists and ignores unknown, hidden and repeated actions',()=>{
  const result=presentation({menu:['matches','store','future','matches','chats'],hidden:['chats','calls'],
    showRecent:false,carouselPageSize:16,newStoreItems:["avatar-test",42]});
  assert.deepEqual(result.menu.slice(0,3),['matches','store','games']);
  assert.equal(result.menu.length,drawerItems.length-2);
  assert.deepEqual(result.newStoreItems,['avatar-test']);
  assert.equal(result.showRecent,false);
  assert.equal(result.showSearch,true);
  assert.equal(result.carouselPageSize,16);
  assert.deepEqual(presentation({menu:'unknown',hidden:drawerItems,carouselPageSize:9999}),presentation(null));
});
