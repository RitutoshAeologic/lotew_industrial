import React from 'react';
import { USE_MOCK_API } from '../../core/constants/appConstants';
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

  const handleResetDemo = () => {
    resetLedger();
    resetOperator();
    resetReplay();
    showToast('Demo state reset to initial baseline.');
  };

  const handleToggleFailure = () => {
    toggleEngineFailure();
    showToast(
      !engineFailure
        ? 'Simulated engine failure: evaluations show EVALUATION UNAVAILABLE (never ACT).'
        : 'Simulated engine restored.'
    );
  };

  return (
    <div className="demostrip">
      <span>
        <b>DEMONSTRATION ENVIRONMENT</b> · Fictional entities &amp; simulated outcomes · Mode:{' '}
        <b>{USE_MOCK_API ? 'Browser Mock' : 'FastAPI Connected'}</b>
      </span>
      <div className="actions">
        <button
          type="button"
          className={`btn ${engineFailure ? 'red' : ''}`}
          onClick={handleToggleFailure}
        >
          Simulate engine failure: {engineFailure ? 'ON' : 'OFF'}
        </button>
        <button type="button" className="btn" onClick={handleResetDemo}>
          Reset demo
        </button>
      </div>
    </div>
  );
};
