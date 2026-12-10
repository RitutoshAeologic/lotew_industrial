import React from 'react';
import { Outlet } from 'react-router-dom';
import { ENABLE_SANDBOX_CONTROLS } from '../../core/constants/appConstants';
import { AddAssetModal } from './AddAssetModal';
import { DecisionRecordModal } from './DecisionRecordModal';
import { DemoStrip } from './DemoStrip';
import { SidebarNav } from './SidebarNav';
import { Toast } from './Toast';
import { TopBar } from './TopBar';

export const AppShell: React.FC = () => {
  return (
    <div className="app">
      <SidebarNav />
      <main className="main">
        <TopBar />
        {ENABLE_SANDBOX_CONTROLS ? <DemoStrip /> : null}
        <div className="content">
          <Outlet />
        </div>
      </main>
      <Toast />
      <DecisionRecordModal />
      <AddAssetModal />
    </div>
  );
};
