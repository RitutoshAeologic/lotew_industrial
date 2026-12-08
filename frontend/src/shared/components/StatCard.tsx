import React from 'react';

interface StatCardProps {
  label: string;
  value: string | number;
  subtext: string;
}

export const StatCard: React.FC<StatCardProps> = ({ label, value, subtext }) => {
  return (
    <div className="stat">
      <label>{label}</label>
      <strong>{value}</strong>
      <small>{subtext}</small>
    </div>
  );
};
