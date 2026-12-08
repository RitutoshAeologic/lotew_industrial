import React from 'react';

interface OperatingContextBadgeProps {
  context?: string | null;
  waitRestrictions?: string[];
  ttlRemainingSeconds?: number | null;
  isExpired?: boolean;
}

const CONTEXT_STYLES: Record<string, { bg: string; fg: string; border: string; label: string }> = {
  LOADED: { bg: '#e9f7ef', fg: '#16845b', border: '#9adbb9', label: 'LOADED (COMP=0)' },
  UNLOADED: { bg: '#eef3ff', fg: '#2b5bd7', border: '#b3c8ff', label: 'UNLOADED Idling (COMP=1)' },
  OFFLINE: { bg: '#f2f3f5', fg: '#5a6270', border: '#d1d6e0', label: 'OFFLINE (Motor Off)' },
  SENSOR_GAP: { bg: '#fff4e5', fg: '#b36b00', border: '#f5cc84', label: 'SENSOR GAP (>60s)' },
  STEADY_CYCLE: { bg: '#eef3ff', fg: '#2b5bd7', border: '#b3c8ff', label: 'STEADY CYCLE' },
};

export const OperatingContextBadge: React.FC<OperatingContextBadgeProps> = ({
  context,
  waitRestrictions = [],
  ttlRemainingSeconds,
  isExpired = false,
}) => {
  const key = (context || 'LOADED').toUpperCase();
  const st = CONTEXT_STYLES[key] || CONTEXT_STYLES.LOADED;

  const formatCountdown = (sec?: number | null) => {
    if (sec === null || sec === undefined) return null;
    const mins = Math.floor(sec / 60);
    const rem = sec % 60;
    return `${mins}m ${String(rem).padStart(2, '0')}s`;
  };

  return (
    <span style={{ display: 'inline-flex', flexWrap: 'wrap', gap: '6px', alignItems: 'center' }}>
      <span
        style={{
          display: 'inline-block',
          padding: '2px 8px',
          fontSize: '11px',
          fontWeight: 600,
          borderRadius: '4px',
          background: st.bg,
          color: st.fg,
          border: `1px solid ${st.border}`,
        }}
      >
        Context: {st.label}
      </span>

      {waitRestrictions.length > 0 && (
        <span
          style={{
            display: 'inline-block',
            padding: '2px 8px',
            fontSize: '11px',
            fontWeight: 600,
            borderRadius: '4px',
            background: '#fff3e0',
            color: '#b75e00',
            border: '1px solid #f7c77e',
          }}
        >
          WAIT LOCK: {waitRestrictions.join(' · ')}
        </span>
      )}

      {isExpired ? (
        <span
          style={{
            display: 'inline-block',
            padding: '2px 8px',
            fontSize: '11px',
            fontWeight: 600,
            borderRadius: '4px',
            background: '#fdeaea',
            color: '#bd4b4b',
            border: '1px solid #f2b4b4',
          }}
        >
          TTL EXPIRED · GET MORE EVIDENCE
        </span>
      ) : (
        <span
          style={{
            display: 'inline-block',
            padding: '2px 8px',
            fontSize: '11px',
            fontWeight: 600,
            borderRadius: '4px',
            background: '#f5f7fa',
            color: '#3e4756',
            border: '1px solid #d7dde8',
          }}
        >
          {ttlRemainingSeconds !== undefined && ttlRemainingSeconds !== null
            ? `Authority TTL: ${formatCountdown(ttlRemainingSeconds)} remaining (15m cap)`
            : 'Authority TTL Cap: 15m (900s provisional)'}
        </span>
      )}
    </span>
  );
};
