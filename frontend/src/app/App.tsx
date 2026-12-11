import React from 'react';
import { BrowserRouter } from 'react-router-dom';
import { Toast } from '../shared/components/Toast';
import { AppRoutes } from './routes';

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <AppRoutes />
      <Toast />
    </BrowserRouter>
  );
};

export default App;
