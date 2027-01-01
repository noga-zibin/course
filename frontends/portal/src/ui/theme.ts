// Shared colors are refreshed by applyTheme in components.tsx.
// The empty key is the default. Keep these keys in sync with service.THEME_KEYS.

export interface ThemePalette {
  background: string; surface: string; raised: string; border: string;
  text: string; muted: string; accent: string; ink: string; blue: string;
  purple: string; pink: string; error: string; success: string;
  selectedBackground: string;
}

export const THEME_PALETTES: Record<string, ThemePalette> = {
  '': {
    background: '#10141f', surface: '#171c2a', raised: '#222a3d', border: '#3b4760',
    text: '#eef0f5', muted: '#b8c2d5', accent: '#c6f432', ink: '#10141f', blue: '#70d5ff',
    purple: '#bda8ff', pink: '#ff85b7', error: '#ffaaaa', success: '#c6f432',
    selectedBackground: '#26321c',
  },
  gamenight: {
    background: '#0a0f1e', surface: '#0f1729', raised: '#162138', border: '#2a3a5f',
    text: '#f8f1de', muted: '#bfae8d', accent: '#eaa93c', ink: '#241703', blue: '#6d87b5',
    purple: '#97876a', pink: '#f6c05c', error: '#ff9d9d', success: '#6fce8f',
    selectedBackground: '#2b2110',
  },
  fun: {
    background: '#27154f', surface: '#3a206b', raised: '#523386', border: '#9164cc',
    text: '#fffaff', muted: '#e6d6ff', accent: '#ffdf58', ink: '#2c1046', blue: '#6deaff',
    purple: '#e1b8ff', pink: '#ff9cda', error: '#ffb6bd', success: '#72f6c5',
    selectedBackground: '#622b79',
  },
};

export function themePalette(key: string | undefined): ThemePalette {
  return THEME_PALETTES[key || ''] || THEME_PALETTES[''];
}
