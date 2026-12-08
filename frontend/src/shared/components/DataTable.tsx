import React from 'react';

interface DataTableProps {
  headers: string[];
  rows: React.ReactNode[][];
  wrap?: boolean;
  emptyMessage?: string;
}

export const DataTable: React.FC<DataTableProps> = ({
  headers,
  rows,
  wrap = false,
  emptyMessage = 'No records available.',
}) => {
  if (rows.length === 0) {
    return <p className="small muted">{emptyMessage}</p>;
  }

  return (
    <div className={`tablewrap ${wrap ? 'wraptable' : ''}`.trim()}>
      <table>
        <thead>
          <tr>
            {headers.map((header) => (
              <th key={header}>{header}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIdx) => (
            <tr key={rowIdx}>
              {row.map((cell, cellIdx) => (
                <td key={cellIdx}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};
