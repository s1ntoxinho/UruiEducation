type TelegramWebApp = { initData: string; ready(): void; expand(): void; openTelegramLink?(url: string): void };
type TelegramWindow = Window & { Telegram?: { WebApp?: TelegramWebApp } };

function webApp() {
  return typeof window === 'undefined' ? undefined : (window as TelegramWindow).Telegram?.WebApp;
}

export function miniAppOrigin() {
  if (typeof window === 'undefined') return '';
  return process.env.EXPO_PUBLIC_MINI_APP === '1' || webApp()?.initData ? window.location.origin : '';
}

export function miniAppHeaders(): Record<string, string> {
  const data = miniAppOrigin().startsWith('https://') ? webApp()?.initData : '';
  return data ? { 'X-Telegram-Init-Data': data } : {};
}

export function openBotChat() {
  const url = 'https://t.me/UruiEducation_bot';
  const app = webApp();
  if (app?.openTelegramLink) app.openTelegramLink(url);
  else if (typeof window !== 'undefined') window.location.assign(url);
}

export function showMiniApp() {
  const app = miniAppOrigin() ? webApp() : undefined;
  app?.ready();
  app?.expand();
}

