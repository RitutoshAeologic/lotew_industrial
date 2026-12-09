import React from 'react';
import {
  ACTION_META,
  CYCLE_CONSTANTS,
  DEMO_IDENTITIES,
} from '../../../core/constants/appConstants';
import { makeLinkedEventContent, DEMO_TELEMETRY_BY_ASSET } from '../../../core/data/demoFixtures';
import { useLedgerStore } from '../../../core/store/useLedgerStore';
import { useOperatorStore } from '../../../core/store/useOperatorStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { formatTimeNow } from '../../../core/utils/formatters';
import { SectionCard } from '../../../shared/components/SectionCard';
import { VerdictTag } from '../../../shared/components/StatusTag';
import { operatorRepository } from '../data/operatorRepository';

export const AlertPanel: React.FC = () => {
  const liveSelectedAsset = useOperatorStore((s) => s.liveSelectedAsset);
  const telemetryByAsset = useOperatorStore((s) => s.telemetryByAsset);
  const opState = useOperatorStore((s) => s.opState);
  const liveSet = useOperatorStore((s) => s.liveSet);
  const apiEvaluations = useOperatorStore((s) => s.apiEvaluations);
  const engineFailure = useOperatorStore((s) => s.engineFailure);
  const setOpState = useOperatorStore((s) => s.setOpState);
  const prependDecision = useOperatorStore((s) => s.prependOperatorDecision);
  const updateLatestOutcome = useOperatorStore((s) => s.updateLatestDecisionOutcome);
  const nextEventNum = useOperatorStore((s) => s.incrementLiveEventCounter);

  const appendEntry = useLedgerStore((s) => s.appendEntry);
  const showToast = useUiStore((s) => s.showToast);

  const decisionText = {
    Awaiting: 'No decision recorded yet.',
    ServiceRequested: `Service request raised (${opState.wo}) by ${DEMO_IDENTITIES.OPERATOR_BADGE} at ${opState.decidedAt}. A request is not a stop.`,
    Dismissed: `Alert dismissed by ${DEMO_IDENTITIES.OPERATOR_BADGE} at ${opState.decidedAt}. Nothing else is assumed.`,
  }[opState.decision];

  const execTxt = opState.exec
    ? `Confirmed (simulated): ${opState.exec}`
    : 'Not confirmed. A request or dismissal does not establish what physically happened.';
  const outTxt = opState.outcome || 'Unknown';

  const handleAction = async (choice: 'ServiceRequested' | 'Dismissed') => {
    if (opState.decision !== 'Awaiting') return;
    const nowTime = formatTimeNow();
    const act = choice === 'ServiceRequested' ? 'inspect' : 'continue';
    const backendAction = choice === 'ServiceRequested' ? 'RAISE_SERVICE_REQUEST' : 'DISMISS_ALERT';
    const targetRecordId =
      apiEvaluations[act]?.record_id || `DR-LIVE-${liveSet.cycle}-${ACTION_META[act].code}`;

    const feed = telemetryByAsset[liveSelectedAsset] || DEMO_TELEMETRY_BY_ASSET[liveSelectedAsset];
    const observedSummary = feed?.channels?.length
      ? feed.channels.slice(0, 3).map((c) => `${c.channel} ${c.value} ${c.unit}`).join(', ')
      : 'Telemetry snapshot unavailable';

    try {
      await operatorRepository.logAlertAction({
        asset_id: liveSelectedAsset,
        cycle_id: feed?.cycle || liveSet.cycle,
        action: backendAction,
        operator_user_id: DEMO_IDENTITIES.OPERATOR_EMAIL,
      });
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : 'Backend unreachable; logged in local ledger only.',
        'warning'
      );
    }

    const text =
      choice === 'ServiceRequested'
        ? `Service request ${opState.wo} raised (simulated decision)`
        : 'Alert dismissed (simulated decision)';

    const n = nextEventNum();
    appendEntry(
      'LIVE',
      makeLinkedEventContent(
        'LIVE',
        n,
        'operator_decision',
        liveSet.cycle,
        targetRecordId,
        text,
        `Demo Contractor Ltd · operator ${DEMO_IDENTITIES.OPERATOR_BADGE} (simulated)`
      )
    );

    setOpState({
      decision: choice,
      decidedAt: nowTime,
      linkId: targetRecordId,
    });

    prependDecision({
      time: `Today ${nowTime}`,
      asset: liveSelectedAsset,
      observed: observedSummary,
      verdict: `${ACTION_META[act].name}: ${liveSet.evals[act].verdict}`,
      decision:
        choice === 'ServiceRequested'
          ? `Service request raised (${opState.wo})`
          : 'Alert dismissed',
      owner: DEMO_IDENTITIES.OPERATOR_BADGE,
      exec: 'Not confirmed',
      outcome: 'Unknown',
    });

    showToast(
      choice === 'ServiceRequested'
        ? 'Decision recorded: service request raised. Execution is NOT confirmed and the outcome is unknown.'
        : 'Decision recorded: alert dismissed. Execution and outcome are unknown.',
      choice === 'ServiceRequested' ? 'warning' : 'info'
    );
  };

  const handleRecordExecution = async () => {
    const linkId =
      opState.linkId || `DR-LIVE-${CYCLE_CONSTANTS.ALARM_CUTOFF}-${ACTION_META.inspect.code}`;
    try {
      await operatorRepository.appendOutcome(linkId, {
        event_type: 'EXECUTION_CONFIRMED',
        detail: 'Service visit confirmed by technician (simulated)',
        recorded_by: DEMO_IDENTITIES.OPERATOR_EMAIL,
      });
    } catch {
      // Fallback to browser ledger if record is a browser-only dynamic ID
    }
    const n = nextEventNum();
    appendEntry(
      'LIVE',
      makeLinkedEventContent(
        'LIVE',
        n,
        'execution',
        liveSet.cycle,
        linkId,
        'Service visit confirmed by technician (simulated)',
        'Demo Contractor Ltd'
      )
    );
    setOpState({ exec: 'service visit confirmed by technician' });
    updateLatestOutcome({ exec: 'Confirmed (simulated)' });
    showToast('Execution recorded as a new linked event (simulated).');
  };

  const handleRecordOutcome = async () => {
    const linkId =
      opState.linkId || `DR-LIVE-${CYCLE_CONSTANTS.ALARM_CUTOFF}-${ACTION_META.inspect.code}`;
    const outcomeText =
      'Service visit completed (simulated). No conclusion is drawn about whether a failure was prevented.';
    try {
      await operatorRepository.appendOutcome(linkId, {
        event_type: 'OUTCOME_OBSERVED',
        detail: outcomeText,
        recorded_by: DEMO_IDENTITIES.OPERATOR_EMAIL,
      });
    } catch {
      // Fallback to browser ledger if record is a browser-only dynamic ID
    }
    const n = nextEventNum();
    appendEntry(
      'LIVE',
      makeLinkedEventContent('LIVE', n, 'outcome', liveSet.cycle, linkId, outcomeText, 'n/a')
    );
    setOpState({ outcome: outcomeText });
    updateLatestOutcome({ outcome: 'Recorded (simulated)' });
    showToast('Outcome recorded as a new linked event (simulated).');
  };

  const liveFeed = telemetryByAsset[liveSelectedAsset] || DEMO_TELEMETRY_BY_ASSET[liveSelectedAsset];
  const liveObservedText = liveFeed?.channels?.length
    ? liveFeed.channels.slice(0, 4).map((c) => `${c.channel} ${c.value} ${c.unit}`).join(', ')
    : 'TP2 7.10 bar, DV_pressure 1.70 bar, Oil_temperature 69.4 °C';

  return (
    <SectionCard title={`Alert · ${liveSelectedAsset} (${liveFeed?.episode_id || 'APR_18'})`}>
      <div className="four">
        <div className="part">
          <div className="plabel">1 · Observed or inferred condition</div>
          <p>
            <b>Observed ({liveFeed?.operating_context || 'LOADED'}):</b> {liveObservedText}.{' '}
            <b>Inferred, not confirmed:</b> anomaly / operating state inferred from telemetry.
          </p>
        </div>

        <div className="part">
          <div className="plabel">2 · Lotew&apos;s authority evaluation</div>
          {(['continue', 'inspect', 'restart', 'isolate'] as const).map((k) => {
            const apiV = apiEvaluations[k]?.verdict;
            const verdict = engineFailure ? 'UNAVAILABLE' : apiV || liveSet.evals[k].verdict;
            return (
              <div key={k} className="row" style={{ padding: '5px 0' }}>
                <span>{ACTION_META[k].name}</span>
                <VerdictTag verdict={verdict} />
              </div>
            );
          })}
          <p className="small muted" style={{ margin: '4px 0 0' }}>
            Evaluates each proposed action. It is not a command.
          </p>
        </div>

        <div className="part">
          <div className="plabel">3 · Operator&apos;s actual decision</div>
          <p>{decisionText}</p>
        </div>

        <div className="part">
          <div className="plabel">4 · Confirmed execution and outcome</div>
          <p>
            <b>Execution:</b> {execTxt}
            <br />
            <b>Outcome:</b> {outTxt}
          </p>
        </div>
      </div>

      <div className="actions" style={{ marginTop: '10px' }}>
        {opState.decision === 'Awaiting' ? (
          <>
            <button
              type="button"
              className="btn good"
              onClick={() => void handleAction('ServiceRequested')}
            >
              Raise service request
            </button>
            <button
              type="button"
              className="btn red"
              onClick={() => void handleAction('Dismissed')}
            >
              Dismiss alert
            </button>
          </>
        ) : opState.decision === 'ServiceRequested' && !opState.exec ? (
          <button type="button" className="btn" onClick={() => void handleRecordExecution()}>
            Record confirmed execution (simulated)
          </button>
        ) : opState.decision === 'ServiceRequested' && opState.exec && !opState.outcome ? (
          <button type="button" className="btn" onClick={() => void handleRecordOutcome()}>
            Record outcome (simulated)
          </button>
        ) : (
          <span className="small muted">
            Nothing further to record in this demo. Use &quot;Reset demo&quot; at the top to start
            again.
          </span>
        )}
      </div>

      <p className="small muted">
        No machine-control link exists in this workspace. Independent safety controls are not
        affected by Lotew.
      </p>
    </SectionCard>
  );
};
