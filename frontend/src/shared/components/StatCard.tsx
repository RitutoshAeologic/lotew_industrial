import React from 'react';

interface StatCardProps {
  label: string;
  value: string | number;
  subtext: string;
  loading?: boolean;
}

export const StatCard: React.FC<StatCardProps> = ({ label, value, subtext, loading = false }) => {
  return (
    <div className="stat" aria-busy={loading || undefined}>
      <div className="stat-label">{label}</div>
      {loading ? <div className="shimmer-bar shimmer-stat" aria-label={`Loading ${label}`} /> : <strong>{value}</strong>}
      <small>{subtext}</small>
    </div>
  );
};
