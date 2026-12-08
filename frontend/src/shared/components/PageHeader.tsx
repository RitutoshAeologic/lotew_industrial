import React from 'react';

interface PageHeaderProps {
  eyebrow: string;
  title: string;
  subtitle: string;
  action?: React.ReactNode;
}

export const PageHeader: React.FC<PageHeaderProps> = ({
  eyebrow,
  title,
  subtitle,
  action,
}) => {
  return (
    <div className="head">
      <div>
        <div className="eyebrow">{eyebrow}</div>
        <h1 className="h1">{title}</h1>
        <p className="sub">{subtitle}</p>
      </div>
      {action ? <div>{action}</div> : null}
    </div>
  );
};
