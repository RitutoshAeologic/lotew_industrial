import React from 'react';

interface DataTableProps {
  headers: string[];
  rows: React.ReactNode[][];
  wrap?: boolean;
  emptyMessage?: string;
  loading?: boolean;
  skeletonRows?: number;
  columnAlign?: ('left' | 'center' | 'right')[];
}

export const DataTable: React.FC<DataTableProps> = ({
  headers,
  rows,
  wrap = false,
  emptyMessage = 'No records available.',
  loading = false,
  skeletonRows = 4,
  columnAlign,
}) => {
  if (loading) {
    return (
      <div className={`tablewrap ${wrap ? 'wraptable' : ''}`.trim()} aria-busy="true">
        <table>
          <thead>
            <tr>
              {headers.map((header, idx) => (
                <th key={header} style={columnAlign?.[idx] ? { textAlign: columnAlign[idx] } : undefined}>
                  {header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Array.from({ length: skeletonRows }).map((_, rowIdx) => (
              <tr key={`skeleton-${rowIdx}`}>
                {headers.map((header, cellIdx) => (
                  <td key={`${header}-${cellIdx}`}>
                    <span
                      className="shimmer-bar shimmer-cell"
                      style={{ width: cellIdx === 0 ? '88%' : cellIdx % 2 === 0 ? '64%' : '76%' }}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  if (rows.length === 0) {
    return <p className="small muted">{emptyMessage}</p>;
  }

  return (
    <div className={`tablewrap ${wrap ? 'wraptable' : ''}`.trim()}>
      <table>
        <thead>
          <tr>
            {headers.map((header, idx) => (
              <th key={header} style={columnAlign?.[idx] ? { textAlign: columnAlign[idx] } : undefined}>
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIdx) => (
            <tr key={rowIdx}>
              {row.map((cell, cellIdx) => (
                <td
                  key={cellIdx}
                  style={columnAlign?.[cellIdx] ? { textAlign: columnAlign[cellIdx] } : undefined}
                >
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};
