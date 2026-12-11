import React from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { RoleGuard } from '../core/router/RoleGuard';
import { roleDefaultPath, useAuthStore } from '../core/store/useAuthStore';
import { ActionStandardsPage } from '../features/admin/presentation/ActionStandardsPage';
import { AdminAssetsPage } from '../features/admin/presentation/AdminAssetsPage';
import { AdminOverviewPage } from '../features/admin/presentation/AdminOverviewPage';
import { DatasetsPage } from '../features/admin/presentation/DatasetsPage';
import { TenantDirectoryPage } from '../features/admin/presentation/TenantDirectoryPage';
import { UserManagementPage } from '../features/admin/presentation/UserManagementPage';
import { AcceptInvitePage } from '../features/auth/presentation/AcceptInvitePage';
import { ForgotPasswordPage } from '../features/auth/presentation/ForgotPasswordPage';
import { LoginPage } from '../features/auth/presentation/LoginPage';
import { ResetPasswordPage } from '../features/auth/presentation/ResetPasswordPage';
import { UnauthorizedPage } from '../features/auth/presentation/UnauthorizedPage';
// Inspector role commented out until client requests it
// import { InspectorVerificationPage } from '../features/inspector/presentation/InspectorVerificationPage';
import { ClaimPortfolioPage } from '../features/insurer/presentation/ClaimPortfolioPage';
import { ClaimReplayPage } from '../features/insurer/presentation/ClaimReplayPage';
import { RecordPacksPage } from '../features/insurer/presentation/RecordPacksPage';
import { VerifyIntegrityPage } from '../features/insurer/presentation/VerifyIntegrityPage';
import { ActiveAlarmsPage } from '../features/operator/presentation/ActiveAlarmsPage';
import { ActivityHistoryPage } from '../features/operator/presentation/ActivityHistoryPage';
import { LiveFleetPage } from '../features/operator/presentation/LiveFleetPage';
import { OperationalDecisionsPage } from '../features/operator/presentation/OperationalDecisionsPage';
import { OperatorAssetsPage } from '../features/operator/presentation/OperatorAssetsPage';
import { HandoverBaselinePage } from '../features/yard/presentation/HandoverBaselinePage';
import { YardAssetsPage } from '../features/yard/presentation/YardAssetsPage';
import { YardClaimsPage } from '../features/yard/presentation/YardClaimsPage';
import { YardFleetPage } from '../features/yard/presentation/YardFleetPage';
import { YardRecordsPage } from '../features/yard/presentation/YardRecordsPage';
import { AppShell } from '../shared/components/AppShell';

const RootRedirect: React.FC = () => {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const user = useAuthStore((s) => s.user);
  if (!isAuthenticated || !user) {
    return <Navigate to="/login" replace />;
  }
  return <Navigate to={roleDefaultPath(user.role)} replace />;
};

export const AppRoutes: React.FC = () => {
  return (
    <Routes>
      {/* Invite-only Public Authentication Routes (No /signup) */}
      <Route path="/login" element={<LoginPage />} />
      <Route path="/accept-invite" element={<AcceptInvitePage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/unauthorized" element={<UnauthorizedPage />} />

      <Route element={<AppShell />}>
        <Route path="/" element={<RootRedirect />} />

        {/* Role 1: Platform Admin */}
        <Route
          path="/admin/overview"
          element={
            <RoleGuard allowedRole="admin">
              <AdminOverviewPage />
            </RoleGuard>
          }
        />
        <Route
          path="/admin/tenants"
          element={
            <RoleGuard allowedRole="admin">
              <TenantDirectoryPage />
            </RoleGuard>
          }
        />
        <Route
          path="/admin/datasets"
          element={
            <RoleGuard allowedRole="admin">
              <DatasetsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/admin/assets"
          element={
            <RoleGuard allowedRole="admin">
              <AdminAssetsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/admin/standards"
          element={
            <RoleGuard allowedRole="admin">
              <ActionStandardsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/admin/users"
          element={
            <RoleGuard allowedRole="admin">
              <UserManagementPage />
            </RoleGuard>
          }
        />

        {/* Role 2: Rental Yard */}
        <Route
          path="/yard/fleet"
          element={
            <RoleGuard allowedRole="yard">
              <YardFleetPage />
            </RoleGuard>
          }
        />
        <Route
          path="/yard/assets"
          element={
            <RoleGuard allowedRole="yard">
              <YardAssetsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/yard/baseline"
          element={
            <RoleGuard allowedRole="yard">
              <HandoverBaselinePage />
            </RoleGuard>
          }
        />
        <Route
          path="/yard/claims"
          element={
            <RoleGuard allowedRole="yard">
              <YardClaimsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/yard/records"
          element={
            <RoleGuard allowedRole="yard">
              <YardRecordsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/yard/team"
          element={
            <RoleGuard allowedRole="yard">
              <UserManagementPage />
            </RoleGuard>
          }
        />

        {/* Role 3: Fleet Operator */}
        <Route
          path="/operator/live"
          element={
            <RoleGuard allowedRole="operator">
              <LiveFleetPage />
            </RoleGuard>
          }
        />
        <Route
          path="/operator/alarms"
          element={
            <RoleGuard allowedRole="operator">
              <ActiveAlarmsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/operator/assets"
          element={
            <RoleGuard allowedRole="operator">
              <OperatorAssetsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/operator/decisions"
          element={
            <RoleGuard allowedRole="operator">
              <OperationalDecisionsPage />
            </RoleGuard>
          }
        />
        <Route
          path="/operator/history"
          element={
            <RoleGuard allowedRole="operator">
              <ActivityHistoryPage />
            </RoleGuard>
          }
        />

        {/* Role 4: Fleet Inspector commented out until client requests it
        <Route
          path="/inspector/inspections"
          element={
            <RoleGuard allowedRole="inspector">
              <InspectorVerificationPage />
            </RoleGuard>
          }
        />
        <Route
          path="/inspector/records"
          element={
            <RoleGuard allowedRole="inspector">
              <YardRecordsPage />
            </RoleGuard>
          }
        />
        */}

        {/* Role 5: Insurer */}
        <Route
          path="/insurer/claims"
          element={
            <RoleGuard allowedRole="insurer">
              <ClaimPortfolioPage />
            </RoleGuard>
          }
        />
        <Route
          path="/insurer/replay"
          element={
            <RoleGuard allowedRole="insurer">
              <ClaimReplayPage />
            </RoleGuard>
          }
        />
        <Route
          path="/insurer/records"
          element={
            <RoleGuard allowedRole="insurer">
              <RecordPacksPage />
            </RoleGuard>
          }
        />
        <Route
          path="/insurer/verify"
          element={
            <RoleGuard allowedRole="insurer">
              <VerifyIntegrityPage />
            </RoleGuard>
          }
        />

        <Route path="*" element={<RootRedirect />} />
      </Route>
    </Routes>
  );
};
