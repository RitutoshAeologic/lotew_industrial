import React from 'react';
import { APP_COLORS } from '../../core/constants/appColors';
import type { TelemetryHistoryPoint } from '../../core/models/workspace';

interface TrendChartSvgProps {
  assetId: string;
  history: TelemetryHistoryPoint[];
}

export const TrendChartSvg: React.FC<TrendChartSvgProps> = ({ assetId, history }) => {
  if (history.length === 0) {
    return (
      <div className="stream-preview">
        <p className="small muted">No telemetry history points available for {assetId}.</p>
      </div>
    );
  }

  const width = 620;
  const height = 110;
  const padLeft = 36;
  const padRight = 24;
  const padTop = 14;
  const padBottom = 24;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const psValues = history.map((p) => p.ps1).filter((v): v is number => v !== null);
  const psMin = Math.min(135, ...(psValues.length ? psValues.map((v) => v - 4) : [135]));
  const psMax = Math.max(165, ...(psValues.length ? psValues.map((v) => v + 4) : [165]));

  const fsValues = history.map((p) => p.fs1).filter((v) => Number.isFinite(v));
  const fsMin = fsValues.length ? Math.min(...fsValues) - 2 : 14;
  const fsMax = fsValues.length ? Math.max(...fsValues) + 2 : 21;

  const xPos = (idx: number): number => {
    if (history.length === 1) return padLeft + plotW / 2;
    return padLeft + (idx / (history.length - 1)) * plotW;
  };

  const yPs1 = (val: number): number => {
    const clamped = Math.max(psMin, Math.min(psMax, val));
    return padTop + ((psMax - clamped) / Math.max(1, psMax - psMin)) * plotH;
  };

  const yFs1 = (val: number): number => {
    const clamped = Math.max(fsMin, Math.min(fsMax, val));
    return padTop + ((fsMax - clamped) / Math.max(1, fsMax - fsMin)) * plotH;
  };

  // Build piecewise PS1 segments so null gaps stay visibly broken (never interpolated)
  const psSegments: string[] = [];
  let currentPath = '';
  history.forEach((pt, idx) => {
    if (pt.ps1 === null) {
      if (currentPath) {
        psSegments.push(currentPath);
        currentPath = '';
      }
    } else {
      const cmd = currentPath ? 'L' : 'M';
      currentPath += `${cmd}${xPos(idx).toFixed(1)} ${yPs1(pt.ps1).toFixed(1)} `;
    }
  });
  if (currentPath) psSegments.push(currentPath);

  const fsPath = history
    .map((pt, idx) => `${idx === 0 ? 'M' : 'L'}${xPos(idx).toFixed(1)} ${yFs1(pt.fs1).toFixed(1)}`)
    .join(' ');

  return (
    <div className="stream-preview">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        aria-label={`Historical cycle trend for ${assetId}`}
      >
        <line
          x1={padLeft}
          y1={yPs1(155)}
          x2={width - padRight}
          y2={yPs1(155)}
          stroke="#dce5f2"
          strokeWidth="1"
          strokeDasharray="4 4"
        />
        <line
          x1={padLeft}
          y1={yPs1(146)}
          x2={width - padRight}
          y2={yPs1(146)}
          stroke="#f5c6c6"
          strokeWidth="1"
          strokeDasharray="3 3"
        />
        <text x="4" y={yPs1(155) + 3} fontSize="8.5" fill={APP_COLORS.muted}>
          155b
        </text>
        <text x="4" y={yPs1(146) + 3} fontSize="8.5" fill={APP_COLORS.red}>
          146b
        </text>

        <path d={fsPath} fill="none" stroke={APP_COLORS.green} strokeWidth="1.7" opacity="0.7" />
        {psSegments.map((d, i) => (
          <path key={i} d={d} fill="none" stroke={APP_COLORS.blue} strokeWidth="2.3" />
        ))}

        {history.map((pt, idx) => {
          const cx = xPos(idx);
          return (
            <g key={pt.cycle}>
              {pt.ps1 !== null ? (
                <circle
                  cx={cx}
                  cy={yPs1(pt.ps1)}
                  r="4"
                  fill={pt.ps1 < 150 ? APP_COLORS.red : APP_COLORS.blue}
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
                    PS1 GAP
                  </text>
                </g>
              )}
              <text
                x={cx}
                y={height - 6}
                textAnchor="middle"
                fontSize="9"
                fill={APP_COLORS.muted}
              >
                Cy.{pt.cycle}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
};
