import React, { useEffect } from 'react';
import {
  BACKEND_ACTION_TO_KEY,
  DEMO_IDENTITIES,
  REPLAY_SPEEDS,
  SCENARIO_ORDER,
} from '../../../core/constants/appConstants';
import { REPLAY_SCENARIOS } from '../../../core/data/demoFixtures';
import type { ActionKey, AuthorityVerdict, BackendScenarioId, DecisionRecord8Field, ScenarioId } from '../../../core/models/authority';
import type { ScenarioEvidenceItem } from '../../../core/models/replay';
import { useReplayStore } from '../../../core/store/useReplayStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { ActionEvaluationCard } from '../../../shared/components/ActionEvaluationCard';
import { Callout } from '../../../shared/components/Callout';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { insurerRepository } from '../data/insurerRepository';

const SCENARIO_TO_BACKEND: Record<ScenarioId, BackendScenarioId> = {
  A: 'SCENARIO_A',
  A2: 'SCENARIO_A2',
  B: 'SCENARIO_B',
  C: 'SCENARIO_C',
};

const KIND_TAG_MAP: Record<
  ScenarioEvidenceItem['kind'],
  { label: string; tone: '' | 'blue' | 'amber' }
> = {
  obs: { label: 'Demo observation (illustrative values)', tone: 'blue' },
  state: { label: 'Derived state · informational, not authority', tone: '' },
  'sim-outcome': { label: 'Simulated outcome · not an evaluation input', tone: 'amber' },
  'sim-action': { label: 'Simulated action', tone: 'amber' },
};

export const ClaimReplayPage: React.FC = () => {
  const scenarioId = useReplayStore((s) => s.scenarioId);
  const currentIdx = useReplayStore((s) => s.currentMilestoneIndex);
  const replaySpeed = useReplayStore((s) => s.replaySpeed);
  const isPlaying = useReplayStore((s) => s.isPlaying);
  const insurerNote = useReplayStore((s) => s.insurerNote);
  const apiReplayResult = useReplayStore((s) => s.apiReplayResult);
  const setScenarioId = useReplayStore((s) => s.setScenarioId);
  const setMilestoneIndex = useReplayStore((s) => s.setMilestoneIndex);
  const seekDelta = useReplayStore((s) => s.seekDelta);
  const setReplaySpeed = useReplayStore((s) => s.setReplaySpeed);
  const setPlaying = useReplayStore((s) => s.setPlaying);
  const stopReplay = useReplayStore((s) => s.stopReplay);
  const saveInsurerNoteLocal = useReplayStore((s) => s.saveInsurerNoteLocal);
  const setApiReplayResult = useReplayStore((s) => s.setApiReplayResult);

  const showToast = useUiStore((s) => s.showToast);

  const [noteStatus, setNoteStatus] = React.useState(insurerNote.status);
  const [noteText, setNoteText] = React.useState(insurerNote.text);

  const scenario = REPLAY_SCENARIOS[scenarioId];
  const steps = scenario.steps;
  const maxIdx = steps.length - 1;
  const clampedIdx = Math.min(currentIdx, maxIdx);
  const currentStep = steps[clampedIdx];

  // Auto-advance timer when Play is active
  useEffect(() => {
    if (!isPlaying) return;
    const id = setInterval(() => {
      const idx = useReplayStore.getState().currentMilestoneIndex;
      const max = REPLAY_SCENARIOS[useReplayStore.getState().scenarioId].steps.length - 1;
      if (idx >= max) {
        stopReplay();
        return;
      }
      setMilestoneIndex(idx + 1);
    }, 1600 / replaySpeed);
    return () => clearInterval(id);
  }, [isPlaying, replaySpeed, setMilestoneIndex, stopReplay]);

  // Keep backend replay synchronized when API mode is active
  useEffect(() => {
    void insurerRepository
      .evaluateReplay({
        tenant_id: DEMO_IDENTITIES.DEFAULT_TENANT_ID,
        asset_id: scenario.asset,
        cutoff_cycle: currentStep.cycle,
        scenario_id: SCENARIO_TO_BACKEND[scenarioId],
      })
      .then((res) => setApiReplayResult(res, null))
      .catch((err) => {
        const msg = err instanceof Error ? err.message : 'Replay fetch failed';
        setApiReplayResult(null, msg);
        showToast(msg, 'warning');
      });
  }, [scenarioId, currentStep.cycle, scenario.asset, setApiReplayResult, showToast]);

  // Last evaluation step if current step is a post-cutoff outcome event
  let evalStepIdx = clampedIdx;
  while (evalStepIdx > 0 && !steps[evalStepIdx].evals) {
    evalStepIdx--;
  }
  const evalStep = steps[evalStepIdx];

  const handleTogglePlay = () => {
    if (isPlaying) {
      stopReplay();
      return;
    }
    if (clampedIdx >= maxIdx) {
      setMilestoneIndex(0);
    }
    setPlaying(true);
  };

  const handleSaveNote = async () => {
    const decisionId = `DR-${scenarioId}-${evalStep.cycle}-INSP`;
    try {
      const res = await insurerRepository.saveDetermination({
        claim_id: DEMO_IDENTITIES.DEFAULT_CASE_ID,
        decision_id: decisionId,
        determination: noteStatus,
        notes: noteText,
        reviewer_user_id: DEMO_IDENTITIES.INSURER_EMAIL,
      });
      saveInsurerNoteLocal(noteStatus, noteText, res.determination_id);
      showToast("Saved in the insurer's own record. No Lotew record was changed.", 'success');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to save insurer note.', 'alert');
    }
  };

  const decision = scenario.decision;
  const decStepIdx = decision ? steps.findIndex((s) => s.cycle === decision.cycle) : -1;

  const liveApiRecords = React.useMemo(() => {
    if (!apiReplayResult?.evaluations_by_action?.length) return undefined;
    const mapped: Partial<Record<ActionKey, DecisionRecord8Field>> = {};
    for (const item of apiReplayResult.evaluations_by_action) {
      const k = BACKEND_ACTION_TO_KEY[item.proposed_action as keyof typeof BACKEND_ACTION_TO_KEY];
      if (!k) continue;
      mapped[k] = {
        evaluation_id: apiReplayResult.decision_id,
        record_id: `${apiReplayResult.decision_id}-${k.toUpperCase()}`,
        tenant_id: apiReplayResult.tenant_id,
        asset_id: apiReplayResult.asset_id,
        cutoff_cycle: apiReplayResult.cutoff_cycle,
        evaluated_at: apiReplayResult.created_at,
        engine_version: 'lotew-core-2.1',
        proposed_action: item.proposed_action,
        evidence_available: apiReplayResult.evidence_available,
        missing_evidence: item.missing_evidence,
        required_standard: item.required_standard,
        verdict: item.verdict as AuthorityVerdict,
        rationale: item.rationale,
        decision_owner: apiReplayResult.decision_owner,
        later_outcome: apiReplayResult.later_outcome,
        what_would_change_this: item.what_would_change_this,
        does_not_authorize_operation: item.does_not_authorize_operation,
        independent_sources_count: 1,
        excluded_fault_channels: [],
        linked_events: [],
        profile_id: apiReplayResult.profile_id,
        operating_context: apiReplayResult.operating_context,
        expires_at: apiReplayResult.expires_at,
        supersedes_decision_id: apiReplayResult.supersedes_decision_id,
        superseded_by_expiry: apiReplayResult.superseded_by_expiry,
        canonical_data_sha256: apiReplayResult.canonical_data_sha256,
        previous_hash: apiReplayResult.previous_hash,
        block_hash: apiReplayResult.block_hash,
        block_index: apiReplayResult.block_index,
      };
    }
    return Object.keys(mapped).length ? mapped : undefined;
  }, [apiReplayResult]);

  return (
    <>
      <PageHeader
        eyebrow="RETROSPECTIVE EVIDENCE REVIEW"
        title="Episode & Claim replay"
        subtitle="Play the MetroPT-3 evidence timeline, move to a cut-off window, and inspect whether evidence then justified each compressor action."
        action={<StatusTag label="PROVISIONAL_ILLUSTRATIVE · UCI MetroPT-3" tone="amber" />}
      />

      <div className="grid">
        <div>
          <SectionCard
            title={`${scenarioId === 'A' || scenarioId === 'A2' ? 'Case CLM-APU01-2020-04 · ' : 'Replay · '}Asset ${scenario.asset}`}
          >
            <div className="field" style={{ margin: '0 0 10px' }}>
              <label htmlFor="scenarioSelect">SCENARIO (each has its own identity)</label>
              <select
                id="scenarioSelect"
                value={scenarioId}
                onChange={(e) => setScenarioId(e.target.value as ScenarioId)}
                style={{ fontWeight: 700 }}
              >
                {SCENARIO_ORDER.map((id) => (
                  <option key={id} value={id}>
                    {REPLAY_SCENARIOS[id].label}
                  </option>
                ))}
              </select>
            </div>

            <Callout variant={scenarioId === 'A' ? 'info' : 'warn'}>
              <StatusTag
                label={apiReplayResult && !apiReplayResult.is_simulated ? 'AUTHENTIC CSV' : 'SIMULATED / ILLUSTRATIVE'}
                tone={apiReplayResult && !apiReplayResult.is_simulated ? 'green' : 'amber'}
              />{' '}
              {scenario.banner}
              {apiReplayResult ? (
                <div className="small muted" style={{ marginTop: '4px' }}>
                  Live Backend Cutoff: <b>{apiReplayResult.cutoff_time_utc}</b> · Context:{' '}
                  <b>{apiReplayResult.operating_context || 'UNKNOWN'}</b>
                  {apiReplayResult.expires_at ? ` · TTL Expires: ${apiReplayResult.expires_at}` : ''}
                </div>
              ) : null}
            </Callout>

            <div className="row">
              <div>
                <b>Question under review</b>
                <span className="small muted">
                  Did the evidence available at this cut-off justify the operational action? Lotew
                  does not decide claims.
                </span>
              </div>
            </div>

            <div className="transport">
              <div className="transport-controls">
                <button type="button" className="btn primary" onClick={handleTogglePlay}>
                  {isPlaying ? 'Ⅱ Pause' : '▶ Play'}
                </button>
                <button type="button" className="btn" onClick={() => seekDelta(-1)}>
                  ⏮ Previous
                </button>
                <button type="button" className="btn" onClick={() => seekDelta(1)}>
                  ⏭ Next
                </button>
                {REPLAY_SPEEDS.map((spd) => (
                  <button
                    key={spd}
                    type="button"
                    className={`btn speed ${replaySpeed === spd ? 'active' : ''}`}
                    onClick={() => setReplaySpeed(spd)}
                  >
                    {spd}×
                  </button>
                ))}
                <span className="playstate">
                  {isPlaying ? `Playing · ${replaySpeed}×` : 'Paused'}
                </span>
              </div>

              <div className="seekline">
                <span>Cy. {steps[0].cycle}</span>
                <input
                  type="range"
                  aria-label="Replay cycle cut-off slider"
                  min={0}
                  max={maxIdx}
                  step={1}
                  value={clampedIdx}
                  onChange={(e) => setMilestoneIndex(Number(e.target.value))}
                />
                <span>Cy. {steps[maxIdx].cycle}</span>
              </div>

              <div
                style={{
                  marginTop: '6px',
                  fontSize: '10px',
                  fontFamily: 'ui-monospace, monospace',
                  textAlign: 'center',
                }}
              >
                <span style={{ color: 'var(--blue)', fontWeight: 800 }}>
                  CUT-OFF: CYCLE {currentStep.cycle} ({clampedIdx + 1}/{steps.length})
                </span>
                <div className="small muted" style={{ marginTop: '2px', fontFamily: 'inherit' }}>
                  5-minute evaluation windows grounded in UCI MetroPT-3 (#791) air compressor telemetry.
                </div>
              </div>
            </div>

            <Callout>
              <b>Cut-off demonstration:</b> only items available at or before the chosen cycle are
              shown as admitted. Assumption: availability time equals the recorded cycle, with zero
              latency.
            </Callout>

            <div style={{ marginTop: '12px' }}>
              {currentStep.evals ? (
                <>
                  <div className="plabel">
                    LOTEW EVALUATION AT CUT-OFF · CYCLE {currentStep.cycle} · one result per proposed
                    action
                  </div>
                  <ActionEvaluationCard
                    evals={currentStep.evals}
                    apiRecords={liveApiRecords}
                    cycle={currentStep.cycle}
                    idPrefix={`DR-${scenario.id}`}
                  />
                </>
              ) : (
                <>
                  <Callout variant="warn">
                    <b>No new evaluation at an outcome event.</b> Outcomes are shown for context
                    after the fact. They are never an evaluation input. The last issued evaluation
                    (cycle {evalStep.cycle}) is shown below, unchanged.
                  </Callout>
                  <div className="plabel" style={{ marginTop: '10px' }}>
                    LAST ISSUED EVALUATION · CYCLE {evalStep.cycle}
                  </div>
                  {evalStep.evals ? (
                    <ActionEvaluationCard
                      evals={evalStep.evals}
                      apiRecords={liveApiRecords}
                      cycle={evalStep.cycle}
                      idPrefix={`DR-${scenario.id}`}
                    />
                  ) : null}
                </>
              )}
            </div>

            <h3 style={{ fontSize: '12px', margin: '16px 0 6px' }}>Evidence at this cut-off</h3>
            <div>
              {steps.map((s, sIdx) =>
                s.evidence.map((evItem) => {
                  const admitted = sIdx <= clampedIdx;
                  const metaTag = KIND_TAG_MAP[evItem.kind];
                  return (
                    <div key={evItem.id} className="row">
                      <div>
                        <b>{evItem.id}</b>
                        <span className="small muted" style={{ display: 'block' }}>
                          {admitted ? evItem.text : 'Not yet available at this cut-off'} · cycle{' '}
                          {s.cycle}
                        </span>
                        <span style={{ marginTop: '3px', display: 'inline-block' }}>
                          <StatusTag label={metaTag.label} tone={metaTag.tone} />
                        </span>
                      </div>
                      <StatusTag
                        label={admitted ? 'Available at cut-off' : 'Not yet available'}
                        tone={admitted ? 'green' : 'redtag'}
                      />
                    </div>
                  );
                })
              )}
            </div>
          </SectionCard>
        </div>

        <div>
          <SectionCard title="Chronological timeline">
            <div className="timeline">
              {steps.map((m, idx) => {
                const cls =
                  idx > clampedIdx ? 'future' : idx === clampedIdx ? 'current' : 'past';
                return (
                  <div key={m.cycle} className={`event ${cls}`}>
                    <small>
                      Cycle {m.cycle} ·{' '}
                      <span
                        style={{
                          color: idx > clampedIdx ? '#bd4b4b' : '#16845b',
                          fontSize: '9px',
                        }}
                      >
                        {idx > clampedIdx ? '[NOT YET AVAILABLE]' : '[AVAILABLE]'}
                      </span>
                    </small>
                    <b>{m.title}</b>
                    <p>{m.evidence[0]?.text}</p>
                  </div>
                );
              })}
            </div>
          </SectionCard>

          <SectionCard
            title="Operator decision and later events"
            extra={<StatusTag label="SIMULATED" tone="amber" />}
          >
            {!decision ? (
              <p className="small muted">No operator decision is modelled in this scenario.</p>
            ) : (
              <>
                <p className="small muted" style={{ marginTop: 0 }}>
                  Separate from Lotew&apos;s evaluation. Not an evaluation input.
                </p>
                <div className="row">
                  <b>Operator decision</b>
                  <span>
                    {clampedIdx >= decStepIdx ? decision.text : 'Not yet taken at this cut-off'}
                  </span>
                </div>
                <div className="row">
                  <b>Decision owner</b>
                  <span>{decision.owner}</span>
                </div>
                <div className="row">
                  <b>Execution</b>
                  <span>
                    {decision.execution && currentStep.cycle >= decision.execution.cycle
                      ? decision.execution.text
                      : 'UNKNOWN (no confirmation recorded)'}
                  </span>
                </div>
                <div className="row">
                  <b>Outcome</b>
                  <span>
                    {decision.outcome && currentStep.cycle >= decision.outcome.cycle
                      ? decision.outcome.text
                      : 'UNKNOWN at this cut-off'}
                  </span>
                </div>
              </>
            )}
          </SectionCard>

          <SectionCard title="Replay integrity rules">
            <div className="row">
              <b>Clock basis</b>
              <span>Availability cycle (demo assumption)</span>
            </div>
            <div className="row">
              <b>Issued evaluations</b>
              <span>Fixed. Nothing on other screens changes them</span>
            </div>
            <div className="row">
              <b>Outcomes</b>
              <span>Shown after the fact only. Never an evaluation input</span>
            </div>
            <div className="row">
              <b>Alternatives</b>
              <span>Separate, labelled scenarios with their own IDs</span>
            </div>
          </SectionCard>

          <SectionCard title="Insurer's own note (separate from Lotew)">
            <p className="small muted">
              Record your own status or determination here. It is stored in your own record, outside
              Lotew&apos;s evaluation, and never changes a Lotew record.
            </p>
            <div className="field">
              <label htmlFor="insStatus">Status</label>
              <select
                id="insStatus"
                value={noteStatus}
                onChange={(e) => setNoteStatus(e.target.value)}
              >
                <option>Under review</option>
                <option>Evidence requested</option>
                <option>Insurer determination recorded</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="insText">Note (your own words)</label>
              <input
                id="insText"
                value={noteText}
                onChange={(e) => setNoteText(e.target.value)}
                placeholder="e.g. requested the service log"
              />
            </div>
            <button type="button" className="btn primary" onClick={() => void handleSaveNote()}>
              Save in insurer record
            </button>
            <div style={{ marginTop: '8px' }}>
              {insurerNote.savedId ? (
                <Callout variant="good">
                  Saved as {insurerNote.savedId}. Status: {insurerNote.status}. Not part of the
                  Lotew Decision Record.
                </Callout>
              ) : (
                <p className="small muted">Nothing saved yet.</p>
              )}
            </div>
          </SectionCard>
        </div>
      </div>
    </>
  );
};
