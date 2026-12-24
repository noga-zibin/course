import {createContext, useContext} from 'react';
import type {PublicAppearance} from '../core/types';

export type PlayerSummary = {
  id: string;
  name: string;
  appearance?: PublicAppearance;
  index: number;
};

type Interactions = {
  open: (player: PlayerSummary) => void;
  block: (id: string, blocked?: boolean) => Promise<void>;
};

export const PlayerInteractionContext = createContext<Interactions | null>(null);

export function usePlayerInteractions() {
  return useContext(PlayerInteractionContext);
}
