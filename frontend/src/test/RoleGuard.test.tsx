import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it } from 'vitest';
import { RoleGuard } from '../core/router/RoleGuard';
import { useAuthStore } from '../core/store/useAuthStore';

describe('RoleGuard (Authenticated RBAC)', () => {
  beforeEach(() => {
    useAuthStore.getState().logout();
  });

  it('redirects unauthenticated visitors to /login', () => {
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
          <Route path="/login" element={<div>Sign In Screen</div>} />
        </Routes>
      </MemoryRouter>
    );
    expect(screen.queryByText('Operator Live View')).not.toBeInTheDocument();
    expect(screen.getByText('Sign In Screen')).toBeInTheDocument();
  });

  it('allows access when authenticated user role matches allowedRole', () => {
    useAuthStore.getState().setSession('jwt-test', {
      user_id: 'operator@metro-ops.example.test',
      email: 'operator@metro-ops.example.test',
      full_name: 'Control Room Operator',
      role: 'operator',
      tenant_id: 'metro_porto',
      user_scope: 'TENANT_SCOPED',
      status: 'ACTIVE',
    });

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

  it('redirects to /unauthorized when authenticated user tries to open another role route', () => {
    useAuthStore.getState().setSession('jwt-test', {
      user_id: 'operator@metro-ops.example.test',
      email: 'operator@metro-ops.example.test',
      full_name: 'Control Room Operator',
      role: 'operator',
      tenant_id: 'metro_porto',
      user_scope: 'TENANT_SCOPED',
      status: 'ACTIVE',
    });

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
          <Route path="/unauthorized" element={<div>403 Forbidden Screen</div>} />
        </Routes>
      </MemoryRouter>
    );
    expect(screen.queryByText('Insurer Replay View')).not.toBeInTheDocument();
    expect(screen.getByText('403 Forbidden Screen')).toBeInTheDocument();
  });
});
