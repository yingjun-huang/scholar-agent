import { create } from 'zustand';

export type WritingTargetTab = 'matrix' | 'draft' | 'audit';

interface WorkspaceState {
  workingPaperIds: number[];
  matrixPresetPaperIds: number[];
  pendingWritingTab: WritingTargetTab | null;

  setWorkingPapers: (paperIds: number[]) => void;
  clearWorkingPapers: () => void;
  handoffToMatrix: (paperIds: number[]) => void;
  consumeMatrixPreset: () => number[];
  consumePendingWritingTab: () => WritingTargetTab | null;
}

function uniqueValidIds(ids: number[], limit = 12): number[] {
  const seen = new Set<number>();
  const out: number[] = [];
  for (const id of ids) {
    if (Number.isFinite(id) && id > 0 && !seen.has(id)) {
      seen.add(id);
      out.push(id);
      if (out.length >= limit) break;
    }
  }
  return out;
}

export const useWorkspaceStore = create<WorkspaceState>((set, get) => ({
  workingPaperIds: [],
  matrixPresetPaperIds: [],
  pendingWritingTab: null,

  setWorkingPapers: (paperIds) => set({ workingPaperIds: uniqueValidIds(paperIds, 24) }),
  clearWorkingPapers: () => set({ workingPaperIds: [] }),

  handoffToMatrix: (paperIds) =>
    set({
      matrixPresetPaperIds: uniqueValidIds(paperIds, 12),
      pendingWritingTab: 'matrix',
    }),

  consumeMatrixPreset: () => {
    const ids = get().matrixPresetPaperIds;
    if (ids.length > 0) set({ matrixPresetPaperIds: [] });
    return ids;
  },

  consumePendingWritingTab: () => {
    const tab = get().pendingWritingTab;
    if (tab !== null) set({ pendingWritingTab: null });
    return tab;
  },
}));
