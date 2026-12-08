import React from 'react';

interface CalloutProps {
  variant?: 'info' | 'warn' | 'good' | 'danger';
  className?: string;
  children: React.ReactNode;
}

export const Callout: React.FC<CalloutProps> = ({
  variant = 'info',
  className = '',
  children,
}) => {
  const variantClass = variant === 'info' ? '' : variant;
  return <div className={`callout ${variantClass} ${className}`.trim()}>{children}</div>;
};
