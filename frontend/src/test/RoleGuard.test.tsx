import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it } from 'vitest';
import { RoleGuard } from '../core/router/RoleGuard';
import { usePersonaStore } from '../core/store/usePersonaStore';

describe('RoleGuard', () => {
  beforeEach(() => {
    usePersonaStore.setState({ role: 'operator' });
  });

  it('allows access when active role matches allowedRole', () => {
    render(
      <MemoryRouter initialEntries={['/operator/live']}>
        <Routes>
          <Route
            path="/operator/live"
            element={
              <RoleGuard allowedRole="operator">
                <div>Operator Live View</div>
              </RoleGuard>
            }
          />
        </Routes>
      </MemoryRouter>
    );
    expect(screen.getByText('Operator Live View')).toBeInTheDocument();
  });

  it('redirects away when active role tries to open restricted insurer route', () => {
    render(
      <MemoryRouter initialEntries={['/insurer/replay']}>
        <Routes>
          <Route
            path="/insurer/replay"
            element={
              <RoleGuard allowedRole="insurer">
                <div>Insurer Replay View</div>
              </RoleGuard>
            }
          />
          <Route path="/operator/live" element={<div>Redirected Operator Home</div>} />
        </Routes>
      </MemoryRouter>
    );
    expect(screen.queryByText('Insurer Replay View')).not.toBeInTheDocument();
    expect(screen.getByText('Redirected Operator Home')).toBeInTheDocument();
  });
});
