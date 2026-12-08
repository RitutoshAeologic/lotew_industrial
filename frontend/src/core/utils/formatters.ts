import type { AuthorityVerdict, DisplayVerdict } from '../models/authority';
import type { TagTone } from '../models/workspace';

export function formatTimeNow(): string {
  return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

export function truncateHash(hash: string, prefixLen = 12, suffixLen = 8): string {
  if (hash.length <= prefixLen + suffixLen + 3) {
    return hash;
  }
  return `${hash.slice(0, prefixLen)}...${hash.slice(-suffixLen)}`;
}

export function toDisplayVerdict(v: AuthorityVerdict | DisplayVerdict | string): DisplayVerdict {
  if (v === 'GET_MORE_EVIDENCE' || v === 'GET MORE EVIDENCE') return 'GET MORE EVIDENCE';
  if (v === 'ENGINE_ERROR' || v === 'UNAVAILABLE') return 'UNAVAILABLE';
  if (v === 'WAIT') return 'WAIT';
  return 'ACT';
}

export function verdictTone(v: AuthorityVerdict | DisplayVerdict | string): TagTone {
  const display = toDisplayVerdict(v);
  if (display === 'ACT') return 'green';
  if (display === 'WAIT') return 'amber';
  if (display === 'GET MORE EVIDENCE') return 'blue';
  return '';
}

export function verdictBorderColor(v: AuthorityVerdict | DisplayVerdict | string): string {
  const display = toDisplayVerdict(v);
  if (display === 'ACT') return '#16845b';
  if (display === 'WAIT') return '#a96b13';
  if (display === 'GET MORE EVIDENCE') return '#3565d4';
  return '#94a3b8';
}

export function deepClone<T>(obj: T): T {
  return JSON.parse(JSON.stringify(obj)) as T;
}
