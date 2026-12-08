import { create } from 'zustand';
import type { RoleId } from '../models/authority';

interface PersonaState {
  role: RoleId;
  setRole: (role: RoleId) => void;
}

export const usePersonaStore = create<PersonaState>((set) => ({
  role: 'admin',
  setRole: (role) => set({ role }),
}));
