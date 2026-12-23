import test from 'node:test';
import assert from 'node:assert/strict';
import { creationAttemptFor } from '../src/shared/api/creationAttempt.ts';

test('retries reuse a key until the payload changes', () => {
  let count = 0;
  const makeKey = () => String(++count);
  const first = creationAttemptFor(null, 'first', makeKey);
  assert.equal(creationAttemptFor(first, 'first', makeKey).key, first.key);
  assert.notEqual(creationAttemptFor(first, 'second', makeKey).key, first.key);
});
