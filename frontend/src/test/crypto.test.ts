import { describe, expect, it } from 'vitest';
import { canonicalJson } from '../core/utils/canonicalJson';
import { sha256Hex } from '../core/utils/sha256';

describe('canonicalJson & sha256', () => {
  it('sorts object keys deterministically without whitespace', () => {
    const a = { z: 1, a: 'hello', nested: { y: true, b: [3, 2, 1] } };
    const b = { nested: { b: [3, 2, 1], y: true }, a: 'hello', z: 1 };
    expect(canonicalJson(a)).toBe('{"a":"hello","nested":{"b":[3,2,1],"y":true},"z":1}');
    expect(canonicalJson(a)).toBe(canonicalJson(b));
    expect(sha256Hex(canonicalJson(a))).toBe(sha256Hex(canonicalJson(b)));
  });

  it('produces exact NIST 64-char SHA-256 hex digest for abc', () => {
    expect(sha256Hex('abc')).toBe(
      'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'
    );
    expect(sha256Hex('')).toHaveLength(64);
  });
});
