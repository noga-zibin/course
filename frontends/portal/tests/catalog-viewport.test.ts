import assert from 'node:assert/strict';
import test from 'node:test';
import {resizedCarouselOffset} from '../src/ui/catalog-viewport';

test('resizing a paged catalog keeps the leading card aligned and the last page reachable', () => {
  // At 820px and 900px, three cards share the row after two 28px margins.
  const tablet = (820 - 56 + 14) / 3;
  const wider = (900 - 56 + 14) / 3;
  const secondPage = resizedCarouselOffset(778, tablet, wider, 6 * wider);
  assert.equal(secondPage, 858);
  assert.equal(secondPage + 3 * wider, 6 * wider);

  // A wider viewport now fits four of the same nine games. Card seven
  // cannot lead the row anymore, so show cards six through nine.
  const desktop = (1240 - 56 + 14) / 4;
  assert.equal(resizedCarouselOffset(6 * wider, wider, desktop, 5 * desktop), 5 * desktop);
});
