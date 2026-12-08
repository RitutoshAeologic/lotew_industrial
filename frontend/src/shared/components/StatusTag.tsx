import React from 'react';
import type { AuthorityVerdict, DisplayVerdict } from '../../core/models/authority';
import type { TagTone } from '../../core/models/workspace';
import { toDisplayVerdict, verdictTone } from '../../core/utils/formatters';

interface StatusTagProps {
  label: string;
  tone?: TagTone;
}

export const StatusTag: React.FC<StatusTagProps> = ({ label, tone = '' }) => {
  return <span className={`tag ${tone}`}>{label}</span>;
};

interface VerdictTagProps {
  verdict: AuthorityVerdict | DisplayVerdict | string;
}

export const VerdictTag: React.FC<VerdictTagProps> = ({ verdict }) => {
  const display = toDisplayVerdict(verdict);
  const label = display === 'UNAVAILABLE' ? 'EVALUATION UNAVAILABLE' : display;
  return <StatusTag label={label} tone={verdictTone(display)} />;
};
