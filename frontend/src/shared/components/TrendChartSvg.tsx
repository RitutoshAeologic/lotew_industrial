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

  const width = 620;
  const height = 115;
  const padLeft = 40;
  const padRight = 24;
  const padTop = 14;
  const padBottom = 24;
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

  return (
    <div className="stream-preview">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        aria-label={`Historical telemetry trend for ${assetId}`}
      >
        <line
          x1={padLeft}
          y1={yPrim(refNominal)}
          x2={width - padRight}
          y2={yPrim(refNominal)}
          stroke="#dce5f2"
          strokeWidth="1"
          strokeDasharray="4 4"
        />
        <line
          x1={padLeft}
          y1={yPrim(lowThresh)}
          x2={width - padRight}
          y2={yPrim(lowThresh)}
          stroke="#f5c6c6"
          strokeWidth="1"
          strokeDasharray="3 3"
        />
        <text x="4" y={yPrim(refNominal) + 3} fontSize="8.5" fill={APP_COLORS.muted}>
          {refNominal.toFixed(1)}{unitSuffix}
        </text>
        <text x="4" y={yPrim(lowThresh) + 3} fontSize="8.5" fill={APP_COLORS.red}>
          {lowThresh.toFixed(1)}{unitSuffix}
        </text>

        {secSegments.map((d, i) => (
          <path key={`sec-${i}`} d={d} fill="none" stroke={APP_COLORS.green} strokeWidth="1.7" opacity="0.7" />
        ))}
        {primSegments.map((d, i) => (
          <path key={`prim-${i}`} d={d} fill="none" stroke={APP_COLORS.blue} strokeWidth="2.3" />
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
                  r="4"
                  fill={isUnloaded ? APP_COLORS.muted : v < lowThresh ? APP_COLORS.red : APP_COLORS.blue}
                  stroke={APP_COLORS.white}
                  strokeWidth="1.5"
                />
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
                    y={padTop + 10}
                    textAnchor="middle"
                    fontSize="8.5"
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
                fontSize="8.5"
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
