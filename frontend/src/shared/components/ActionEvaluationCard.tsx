import React from 'react';
import { ACTION_EVAL_ORDER, ACTION_META } from '../../core/constants/appConstants';
import type { ActionKey, DecisionRecord8Field } from '../../core/models/authority';
import type { EvaluationSnapshot } from '../../core/models/replay';
import { toDisplayVerdict, verdictBorderColor } from '../../core/utils/formatters';
import { Callout } from './Callout';
import { VerdictTag } from './StatusTag';

interface ActionEvaluationCardProps {
  evals: Partial<Record<ActionKey, EvaluationSnapshot>>;
  apiRecords?: Partial<Record<ActionKey, DecisionRecord8Field>>;
  cycle: number;
  idPrefix: string;
  sealed?: boolean;
  engineFailure?: boolean;
  columns?: 1 | 2;
}

const NAME_ACCENT: Partial<Record<ActionKey, string>> = {
  inspect: '#16845b',
  restart: '#2b5bd7',
  isolate: '#bd4b4b',
};

export const ActionEvaluationCard: React.FC<ActionEvaluationCardProps> = ({
  evals,
  apiRecords,
  cycle,
  idPrefix,
  sealed = true,
  engineFailure = false,
  columns = 1,
}) => {
  return (
    <div className={columns === 2 ? 'eval-grid-2' : undefined}>
      {ACTION_EVAL_ORDER.filter((key) => evals[key] || apiRecords?.[key]).map((actKey) => {
        const meta = ACTION_META[actKey];
        const snap = evals[actKey];
        const apiRec = apiRecords?.[actKey];

        const rawVerdict = engineFailure
          ? 'UNAVAILABLE'
          : apiRec
            ? toDisplayVerdict(apiRec.verdict)
            : snap?.verdict ?? 'UNAVAILABLE';

        const isUnavailable = engineFailure || rawVerdict === 'UNAVAILABLE';
        const borderCol = verdictBorderColor(isUnavailable ? 'UNAVAILABLE' : rawVerdict);
        const titleColor = NAME_ACCENT[actKey];

        if (isUnavailable) {
          return (
            <div
              key={actKey}
              className="evalrow"
              style={{ borderLeft: `4px solid ${borderCol}` }}
            >
              <div className="row" style={{ border: 0, padding: '0 0 6px' }}>
                <b style={titleColor ? { color: titleColor } : undefined}>{meta.name}</b>
                <VerdictTag verdict="UNAVAILABLE" />
              </div>
              <p className="small" style={{ margin: 0 }}>
                Technical failure. <b>This is not a verdict and not ACT.</b> No action is
                authorised by this status. Evaluations already issued are unchanged and stay in the
                ledger.
              </p>
            </div>
          );
        }

        const standard = apiRec ? apiRec.required_standard : `${meta.std} ${meta.ver} (illustrative)`;
        const rationale = apiRec ? apiRec.rationale : snap?.rationale ?? '';
        const missing = apiRec ? apiRec.missing_evidence : snap?.missing ?? [];
        const change = apiRec ? apiRec.what_would_change_this : snap?.change ?? '';
        const recordId = apiRec ? apiRec.record_id : `${idPrefix}-${cycle}-${meta.code}`;
        const evalCycle = apiRec ? apiRec.cutoff_cycle : cycle;
        const isAutoExpired = Boolean(
          apiRec?.superseded_by_expiry || apiRec?.supersedes_decision_id
        );
        const validUntilTxt = isAutoExpired
          ? `TTL EXPIRED AUTOMATICALLY${apiRec?.supersedes_decision_id ? ` (supersedes ${apiRec.supersedes_decision_id})` : ''}`
          : apiRec?.expires_at
            ? `expires at ${apiRec.expires_at} (900s provisional TTL)`
            : snap?.validUntil
              ? `evidence fresh until window ${snap.validUntil}`
              : 'no active ACT TTL window';

        const showWaitSafetyBanner = actKey === 'continue' && rawVerdict === 'WAIT';

        return (
          <div key={actKey} className="evalrow" style={{ borderLeft: `4px solid ${borderCol}` }}>
            <div className="row" style={{ border: 0, padding: '0 0 6px' }}>
              <b style={titleColor ? { color: titleColor } : undefined}>{meta.name}</b>
              <VerdictTag verdict={rawVerdict} />
            </div>

            {showWaitSafetyBanner ? (
              <Callout variant="warn" className="small">
                <b>WAIT — Does NOT authorize continued operation.</b>
              </Callout>
            ) : null}

            {isAutoExpired ? (
              <Callout variant="danger" className="small">
                <b>TTL EXPIRED AUTOMATICALLY (15m limit exceeded)</b> — superseded prior ACT in append-only log.
              </Callout>
            ) : null}

            <div className="kv">
              <span>Why</span>
              <span>{rationale}</span>
            </div>
            <div className="kv">
              <span>Missing evidence</span>
              <span>
                {missing.length > 0 ? missing.map((m) => `• ${m}`).join(' | ') : 'None identified'}
              </span>
            </div>
            <details style={{ marginTop: '6px' }}>
              <summary className="small muted" style={{ cursor: 'pointer' }}>
                Standard, change criteria &amp; record ID
              </summary>
              <div style={{ marginTop: '6px' }}>
                <div className="kv">
                  <span>Standard</span>
                  <span>{standard}</span>
                </div>
                <div className="kv">
                  <span>What would change this</span>
                  <span>{change}</span>
                </div>
                <div className="small muted">
                  ID {recordId}
                  {sealed ? '' : ' (preview — not sealed)'} · evaluated at cycle {evalCycle} ·{' '}
                  {validUntilTxt}
                </div>
              </div>
            </details>
          </div>
        );
      })}
    </div>
  );
};
