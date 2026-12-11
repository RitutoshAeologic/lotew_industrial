import React from 'react';
import { APP_COLORS } from '../../core/constants/appColors';
import type { TelemetryHistoryPoint } from '../../core/models/workspace';

interface TrendChartSvgProps {
  assetId: string;
  history: TelemetryHistoryPoint[];
  primaryChannel?: string;
  secondaryChannel?: string;
  primaryUnit?: string;
  thresholdLow?: number;
  nominalRef?: number;
}

const getPointValue = (pt: TelemetryHistoryPoint, channel: string): number | null => {
  if (pt.values && channel in pt.values) {
    return pt.values[channel] ?? null;
  }
  const lowKey = channel.toLowerCase();
  if (lowKey === 'ps1' && pt.ps1 !== undefined) return pt.ps1 ?? null;
  if (lowKey === 'fs1' && pt.fs1 !== undefined) return pt.fs1 ?? null;
  if (lowKey === 'ts1' && pt.ts1 !== undefined) return pt.ts1 ?? null;
  return null;
};

export const TrendChartSvg: React.FC<TrendChartSvgProps> = ({
  assetId,
  history,
  primaryChannel,
  secondaryChannel,
  primaryUnit,
  thresholdLow,
  nominalRef,
}) => {
  if (history.length === 0) {
    return (
      <div className="stream-preview">
        <p className="small muted">No telemetry history points available for {assetId}.</p>
      </div>
    );
  }

  const width = 920;
  const height = 205;
  const padLeft = 58;
  const padRight = 24;
  const padTop = 16;
  const padBottom = 26;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const inferredKeys = Object.keys(history.find((pt) => pt.values && Object.keys(pt.values).length > 0)?.values || {});
  const isLegacyHydraulic = history.some((pt) => pt.ps1 !== undefined && !pt.values);
  const effectivePrimary = primaryChannel || (isLegacyHydraulic ? 'PS1' : inferredKeys[0] || 'TP2');
  const effectiveSecondary =
    secondaryChannel || (isLegacyHydraulic ? 'FS1' : inferredKeys[1] || inferredKeys[0] || 'Oil_temperature');

  const rawPrimValues = history
    .map((p) => getPointValue(p, effectivePrimary))
    .filter((v): v is number => v !== null && Number.isFinite(v));
  const dataMax = rawPrimValues.length ? Math.max(...rawPrimValues) : 10;
  const dataMin = rawPrimValues.length ? Math.min(...rawPrimValues) : 0;
  const refNominal = nominalRef ?? (rawPrimValues.length ? dataMax : 9.1);
  const lowThresh = thresholdLow ?? (rawPrimValues.length ? Math.max(0, dataMin + (dataMax - dataMin) * 0.25) : 7.5);
  const unitSuffix = primaryUnit || (effectivePrimary === 'PS1' || effectivePrimary === 'TP2' ? 'b' : '');

  const primValues = history
    .map((p) => getPointValue(p, effectivePrimary))
    .filter((v): v is number => v !== null && Number.isFinite(v));
  const primMin = primValues.length ? Math.min(lowThresh - 1, ...primValues) - 0.5 : 0;
  const primMax = primValues.length ? Math.max(refNominal + 0.5, ...primValues) + 0.5 : 12;

  const secValues = history
    .map((p) => getPointValue(p, effectiveSecondary))
    .filter((v): v is number => v !== null && Number.isFinite(v));
  const secMin = secValues.length ? Math.min(...secValues) - 2 : 0;
  const secMax = secValues.length ? Math.max(...secValues) + 2 : 100;

  const xPos = (idx: number): number => {
    if (history.length === 1) return padLeft + plotW / 2;
    return padLeft + (idx / (history.length - 1)) * plotW;
  };

  const yPrim = (val: number): number => {
    const clamped = Math.max(primMin, Math.min(primMax, val));
    return padTop + ((primMax - clamped) / Math.max(0.5, primMax - primMin)) * plotH;
  };

  const ySec = (val: number): number => {
    const clamped = Math.max(secMin, Math.min(secMax, val));
    return padTop + ((secMax - clamped) / Math.max(0.5, secMax - secMin)) * plotH;
  };

  const primSegments: string[] = [];
  let currentPath = '';
  history.forEach((pt, idx) => {
    const v = getPointValue(pt, effectivePrimary);
    if (v === null) {
      if (currentPath) {
        primSegments.push(currentPath);
        currentPath = '';
      }
    } else {
      const cmd = currentPath ? 'L' : 'M';
      currentPath += `${cmd}${xPos(idx).toFixed(1)} ${yPrim(v).toFixed(1)} `;
    }
  });
  if (currentPath) primSegments.push(currentPath);

  const secSegments: string[] = [];
  let secPath = '';
  history.forEach((pt, idx) => {
    const v = getPointValue(pt, effectiveSecondary);
    if (v === null) {
      if (secPath) {
        secSegments.push(secPath);
        secPath = '';
      }
    } else {
      const cmd = secPath ? 'L' : 'M';
      secPath += `${cmd}${xPos(idx).toFixed(1)} ${ySec(v).toFixed(1)} `;
    }
  });
  if (secPath) secSegments.push(secPath);

  const nomY = yPrim(refNominal);
  const rawLowY = yPrim(lowThresh);
  const lowLabelY = Math.abs(rawLowY - nomY) < 13 ? nomY + 13 : rawLowY;

  return (
    <div className="stream-preview">
      <div
        style={{
          display: 'flex',
          gap: '14px',
          flexWrap: 'wrap',
          alignItems: 'center',
          fontSize: '11px',
          color: APP_COLORS.muted,
          marginBottom: '6px',
        }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px', fontWeight: 600, color: '#1e293b' }}>
          <span style={{ width: 10, height: 3, borderRadius: 2, background: APP_COLORS.blue, display: 'inline-block' }} />
          {effectivePrimary}
          {unitSuffix ? ` (${unitSuffix})` : ''}
        </span>
        {secValues.length > 0 && effectiveSecondary !== effectivePrimary ? (
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px', fontWeight: 600, color: '#1e293b' }}>
            <span style={{ width: 10, height: 3, borderRadius: 2, background: APP_COLORS.green, display: 'inline-block' }} />
            {effectiveSecondary}
          </span>
        ) : null}
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px' }}>
          <span style={{ width: 12, borderTop: '1.5px dashed #94a3b8', display: 'inline-block' }} />
          Nominal {refNominal.toFixed(1)}
          {unitSuffix ? ` ${unitSuffix}` : ''}
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px', color: APP_COLORS.red }}>
          <span style={{ width: 12, borderTop: `1.5px dashed ${APP_COLORS.red}`, display: 'inline-block' }} />
          Low thresh {lowThresh.toFixed(1)}
          {unitSuffix ? ` ${unitSuffix}` : ''}
        </span>
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="xMidYMid meet"
        aria-label={`Historical telemetry trend for ${assetId}`}
      >
        <line
          x1={padLeft}
          y1={nomY}
          x2={width - padRight}
          y2={nomY}
          stroke="#cbd5e1"
          strokeWidth="1"
          strokeDasharray="4 4"
        />
        <line
          x1={padLeft}
          y1={rawLowY}
          x2={width - padRight}
          y2={rawLowY}
          stroke="#f5c6c6"
          strokeWidth="1"
          strokeDasharray="3 3"
        />
        <text x="4" y={nomY + 3} fontSize="10" fill={APP_COLORS.muted}>
          {refNominal.toFixed(1)}
          {unitSuffix ? ` ${unitSuffix}` : ''}
        </text>
        <text x="4" y={lowLabelY + 3} fontSize="10" fill={APP_COLORS.red}>
          {lowThresh.toFixed(1)}
          {unitSuffix ? ` ${unitSuffix}` : ''}
        </text>

        {secSegments.map((d, i) => (
          <path key={`sec-${i}`} d={d} fill="none" stroke={APP_COLORS.green} strokeWidth="2" opacity="0.75" />
        ))}
        {primSegments.map((d, i) => (
          <path key={`prim-${i}`} d={d} fill="none" stroke={APP_COLORS.blue} strokeWidth="2.5" />
        ))}

        {history.map((pt, idx) => {
          const cx = xPos(idx);
          const v = getPointValue(pt, effectivePrimary);
          const isUnloaded = pt.operating_context === 'UNLOADED';
          const isGap = pt.operating_context === 'SENSOR_GAP' || v === null;
          return (
            <g key={`${pt.cycle}-${idx}`}>
              {!isGap && v !== null ? (
                <circle
                  cx={cx}
                  cy={yPrim(v)}
                  r="4.2"
                  fill={isUnloaded ? APP_COLORS.muted : v < lowThresh ? APP_COLORS.red : APP_COLORS.blue}
                  stroke={APP_COLORS.white}
                  strokeWidth="1.5"
                >
                  <title>{`W.${pt.cycle} · ${effectivePrimary}: ${v.toFixed(2)}${unitSuffix ? ` ${unitSuffix}` : ''} (${pt.operating_context || 'LOADED'})`}</title>
                </circle>
              ) : (
                <g>
                  <line
                    x1={cx}
                    y1={padTop}
                    x2={cx}
                    y2={height - padBottom}
                    stroke={APP_COLORS.amber}
                    strokeDasharray="2 2"
                  />
                  <text
                    x={cx}
                    y={padTop + 12}
                    textAnchor="middle"
                    fontSize="9.5"
                    fontWeight="700"
                    fill={APP_COLORS.amber}
                  >
                    GAP
                  </text>
                </g>
              )}
              <text
                x={cx}
                y={height - 6}
                textAnchor="middle"
                fontSize="10"
                fill={APP_COLORS.muted}
              >
                W.{pt.cycle}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
};
