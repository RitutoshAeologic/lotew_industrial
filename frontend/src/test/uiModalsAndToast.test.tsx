import { describe, expect, it, beforeEach } from 'vitest';
import { act, render, screen, fireEvent } from '@testing-library/react';
import { useUiStore } from '../core/store/useUiStore';
import { Toast } from '../shared/components/Toast';
import { ModalDialog } from '../shared/components/ModalDialog';

describe('Dynamic Toast & Website Modal Components', () => {
  beforeEach(() => {
    useUiStore.getState().clearToast();
  });

  it('queues and renders dynamic alert and success toasts and allows dismissing', () => {
    render(<Toast />);
    act(() => {
      useUiStore.getState().showToast('Level 2 hydraulic alarm active', {
        tone: 'alert',
        title: 'Active Alert',
      });
      useUiStore.getState().showToast('Tenant created successfully', 'success');
    });

    expect(screen.getByText('Level 2 hydraulic alarm active')).toBeInTheDocument();
    expect(screen.getByText('Tenant created successfully')).toBeInTheDocument();

    const dismissButtons = screen.getAllByRole('button', { name: 'Dismiss notification' });
    fireEvent.click(dismissButtons[0]);
    expect(screen.queryByText('Level 2 hydraulic alarm active')).not.toBeInTheDocument();
    expect(screen.getByText('Tenant created successfully')).toBeInTheDocument();
  });

  it('renders accessible website ModalDialog and closes via close button or Escape', () => {
    let closed = false;
    render(
      <ModalDialog
        isOpen={true}
        title="Create Tenant Workspace"
        onClose={() => {
          closed = true;
        }}
      >
        <div>Custom website modal body</div>
      </ModalDialog>
    );

    expect(screen.getByRole('dialog', { name: 'Create Tenant Workspace' })).toBeInTheDocument();
    expect(screen.getByText('Custom website modal body')).toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(closed).toBe(true);
  });
});
