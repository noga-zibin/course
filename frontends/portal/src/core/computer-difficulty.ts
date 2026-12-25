export const COMPUTER_MOVE_BUDGET_MS = {easy: 1000, medium: 2000, hard: 4000} as const;

export type ComputerDifficulty = keyof typeof COMPUTER_MOVE_BUDGET_MS;
