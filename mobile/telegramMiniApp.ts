type TelegramWebApp = { initData: string; ready(): void; expand(): void };
type TelegramWindow = Window & { Telegram?: { WebApp?: TelegramWebApp } };

function webApp() {
  return typeof window === 'undefined' ? undefined : (window as TelegramWindow).Telegram?.WebApp;
}

export function miniAppOrigin() {
  return process.env.EXPO_PUBLIC_MINI_APP === '1' && typeof window !== 'undefined' ? window.location.origin : '';
}

export function miniAppHeaders(): Record<string, string> {
  const data = miniAppOrigin().startsWith('https://') ? webApp()?.initData : '';
  return data ? { 'X-Telegram-Init-Data': data } : {};
}

export function showMiniApp() {
  const app = miniAppOrigin() ? webApp() : undefined;
  app?.ready();
  app?.expand();
}

