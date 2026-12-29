import { isDark, themeMode } from './theme';

export function applyTheme(): void {
  document.documentElement.setAttribute(
    'data-theme',
    isDark(themeMode(), window.matchMedia('(prefers-color-scheme: dark)').matches)
      ? 'dark'
      : 'light',
  );
}
