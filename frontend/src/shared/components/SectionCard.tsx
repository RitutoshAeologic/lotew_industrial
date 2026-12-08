import React from 'react';

interface SectionCardProps {
  title: string;
  extra?: React.ReactNode;
  children: React.ReactNode;
}

export const SectionCard: React.FC<SectionCardProps> = ({ title, extra, children }) => {
  return (
    <section className="card">
      <div className="cardhead">
        <h2>{title}</h2>
        {extra ? <div>{extra}</div> : null}
      </div>
      {children}
    </section>
  );
};
