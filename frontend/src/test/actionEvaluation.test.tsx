import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { buildLiveEvalSet } from '../core/data/demoFixtures';
import { ActionEvaluationCard } from '../shared/components/ActionEvaluationCard';

describe('ActionEvaluationCard Safety & Three Verdicts', () => {
  it('displays WAIT safety banner and all 3 distinct verdicts on the same evidence', () => {
    const set = buildLiveEvalSet(false);
    render(<ActionEvaluationCard evals={set.evals} cycle={4} idPrefix="DR-LIVE" />);

    expect(screen.getByText('ACT')).toBeInTheDocument();
    expect(screen.getAllByText('GET MORE EVIDENCE').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('WAIT')).toBeInTheDocument();
    expect(
      screen.getByText('WAIT — Does NOT authorize continued operation.')
    ).toBeInTheDocument();
  });

  it('renders EVALUATION UNAVAILABLE (never ACT) when engineFailure is true', () => {
    const set = buildLiveEvalSet(false);
    render(
      <ActionEvaluationCard evals={set.evals} cycle={4} idPrefix="DR-LIVE" engineFailure />
    );

    const unavailableTags = screen.getAllByText('EVALUATION UNAVAILABLE');
    expect(unavailableTags).toHaveLength(4);
    expect(screen.queryByText('ACT')).not.toBeInTheDocument();
    expect(screen.getAllByText(/This is not a verdict and not ACT\./i)).toHaveLength(4);
  });
});
