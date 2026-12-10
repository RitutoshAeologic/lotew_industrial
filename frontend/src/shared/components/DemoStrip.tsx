import React, { useState } from 'react';
import { ENABLE_SANDBOX_CONTROLS, USE_MOCK_API } from '../../core/constants/appConstants';
import { useLedgerStore } from '../../core/store/useLedgerStore';
import { useOperatorStore } from '../../core/store/useOperatorStore';
import { useReplayStore } from '../../core/store/useReplayStore';
import { useUiStore } from '../../core/store/useUiStore';

export const DemoStrip: React.FC = () => {
  const engineFailure = useOperatorStore((s) => s.engineFailure);
  const toggleEngineFailure = useOperatorStore((s) => s.toggleEngineFailure);
  const resetOperator = useOperatorStore((s) => s.resetOperator);
  const resetReplay = useReplayStore((s) => s.resetReplay);
  const resetLedger = useLedgerStore((s) => s.resetLedger);
  const showToast = useUiStore((s) => s.showToast);
  const [showMethodology, setShowMethodology] = useState(false);

  const handleResetDemo = () => {
    resetLedger();
    resetOperator();
    resetReplay();
    showToast('Workspace state reset to initial baseline.');
  };

  const handleToggleFailure = () => {
    toggleEngineFailure();
    showToast(
      !engineFailure
        ? 'Fail-safe test active: evaluations return EVALUATION UNAVAILABLE (never ACT).'
        : 'Authority engine restored.'
    );
  };

  return (
    <div className="demostrip">
      <span>
        <b>UCI METROPT-3 HISTORICAL TELEMETRY</b> · Provisional action standards · Engine:{' '}
        <b>{USE_MOCK_API ? 'Local Fixture' : 'FastAPI Connected'}</b>
      </span>
      <div className="actions">
        <button
          type="button"
          className="btn sm"
          onClick={() => setShowMethodology((v) => !v)}
        >
          {showMethodology ? 'Hide Methodology' : '? Methodology'}
        </button>
        {ENABLE_SANDBOX_CONTROLS ? (
          <>
            <button
              type="button"
              className={`btn ${engineFailure ? 'red' : ''}`}
              onClick={handleToggleFailure}
            >
              Simulate engine failure: {engineFailure ? 'ON' : 'OFF'}
            </button>
            <button type="button" className="btn" onClick={handleResetDemo}>
              Reset workspace
            </button>
          </>
        ) : null}
      </div>
      {showMethodology ? (
        <div className="methodology-popover">
          Lotew separates descriptive telemetry signals from deterministic authority verdicts. Every record preserves
          Occurred, Documented, Ingested, and Available timestamps, enforces a provisional 15-minute freshness TTL,
          never converts WAIT or missing corroboration into ACT, and seals decisions into an append-only SHA-256 chain.
        </div>
      ) : null}
    </div>
  );
};
