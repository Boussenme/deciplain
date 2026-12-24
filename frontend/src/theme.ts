/** Appearance choice for this computer's window. Dark stays the default. */
export type ThemeChoice = 'dark' | 'light' | 'system';

const KEY = 'deciplain_ui_pref_theme';
const lightQuery = () => window.matchMedia('(prefers-color-scheme: light)');

export function getThemeChoice(): ThemeChoice {
  try {
    const stored = window.localStorage.getItem(KEY);
    return stored === 'light' || stored === 'system' ? stored : 'dark';
  } catch {
    return 'dark';
  }
}

export function applyTheme(choice: ThemeChoice = getThemeChoice()): void {
  const light = choice === 'light' || (choice === 'system' && lightQuery().matches);
  document.documentElement.dataset.theme = light ? 'light' : 'dark';
  document
    .querySelector('meta[name="theme-color"]')
    ?.setAttribute('content', light ? '#EEEEEB' : '#141519');
}

export function setThemeChoice(choice: ThemeChoice): void {
  try {
    window.localStorage.setItem(KEY, choice);
  } catch {
    /* Private storage can be unavailable; the choice then lasts until the window closes. */
  }
  applyTheme(choice);
}

export function followSystemTheme(): void {
  lightQuery().addEventListener('change', () => applyTheme());
}
