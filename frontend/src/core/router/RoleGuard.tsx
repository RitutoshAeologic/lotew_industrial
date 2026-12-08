import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { ROLE_CONFIG } from '../constants/appConstants';
import type { RoleId } from '../models/authority';
import { usePersonaStore } from '../store/usePersonaStore';

interface RoleGuardProps {
  allowedRole: RoleId;
  children: React.ReactNode;
}

export const RoleGuard: React.FC<RoleGuardProps> = ({ allowedRole, children }) => {
  const activeRole = usePersonaStore((s) => s.role);
  const location = useLocation();

  if (activeRole !== allowedRole) {
    const defaultPath = ROLE_CONFIG[activeRole].nav[0].path;
    return <Navigate to={defaultPath} state={{ from: location.pathname }} replace />;
  }

  return <>{children}</>;
};
