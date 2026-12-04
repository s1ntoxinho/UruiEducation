import { useRefreshableData } from './refreshableData';
import { Platform } from 'react-native';
import { miniAppOrigin } from './telegramMiniApp';

export const WEATHER_CITY = 'Якутск';
export const WEATHER_SOURCE = 'https://open-meteo.com/';

export type WeatherDay = { date: string; low: number; high: number; feelsLow: number; code: number; wind: number; precipitation: number | null };
export type Weather = {
  provider?: string;
  current: { temperature: number; feels: number; code: number; humidity: number | null; wind: number };
  hours: { label: string; temperature: number; code: number }[];
  days: WeatherDay[];
};

const query = new URLSearchParams({
  latitude: '62.03', longitude: '129.73', timezone: 'Asia/Yakutsk', forecast_days: '7',
  wind_speed_unit: 'ms', current: 'temperature_2m,apparent_temperature,weather_code,relative_humidity_2m,wind_speed_10m',
  hourly: 'temperature_2m,weather_code',
  daily: 'temperature_2m_min,temperature_2m_max,apparent_temperature_min,weather_code,wind_speed_10m_max,precipitation_probability_max',
});

const isNumber = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);

async function forecast(signal: AbortSignal): Promise<Weather> {
  const bridge = miniAppOrigin() || process.env.EXPO_PUBLIC_STUDY_CHAT_URL || (Platform.OS === 'web' ? 'http://127.0.0.1:8765/' : undefined);
  if (bridge) {
    let response: Response | undefined;
    try { response = await fetch(new URL('/api/weather', bridge).toString(), { signal }); }
    catch (error) { if (signal.aborted) throw error; }
    if (response?.ok) return await response.json() as Weather;
    if (response && response.status !== 404) throw new Error('Прогноз недоступен');
  }
  const response = await fetch('https://api.open-meteo.com/v1/forecast?' + query.toString(), { signal });
  if (!response.ok) throw new Error('Weather response unavailable');
  const { current, daily, hourly } = await response.json();
  if (!current || !daily || !hourly || typeof current.time !== 'string'
    || ![current.temperature_2m, current.apparent_temperature, current.weather_code, current.wind_speed_10m].every(isNumber)
    || ![daily.time, daily.temperature_2m_min, daily.temperature_2m_max, daily.apparent_temperature_min, daily.weather_code,
      daily.wind_speed_10m_max, daily.precipitation_probability_max, hourly.time, hourly.temperature_2m, hourly.weather_code].every(Array.isArray)) {
    throw new Error('Invalid forecast');
  }
  const days = (daily.time as string[]).flatMap((date, index) => {
    const values = [daily.temperature_2m_min[index], daily.temperature_2m_max[index], daily.apparent_temperature_min[index],
      daily.weather_code[index], daily.wind_speed_10m_max[index]];
    const precip = daily.precipitation_probability_max[index];
    if (typeof date !== 'string' || !values.every(isNumber)) return [];
    const [low, high, feelsLow, code, wind] = values;
    return [{ date, low, high, feelsLow, code, wind, precipitation: isNumber(precip) ? precip : null }];
  });
  const hours = (hourly.time as string[]).flatMap((time, index) => {
    const temperature = hourly.temperature_2m[index];
    const code = hourly.weather_code[index];
    return typeof time === 'string' && time >= current.time.slice(0, 13) && isNumber(temperature) && isNumber(code)
      ? [{ label: time.slice(11, 16), temperature, code }] : [];
  }).slice(0, 9);
  return { current: { temperature: current.temperature_2m, feels: current.apparent_temperature, code: current.weather_code,
    humidity: isNumber(current.relative_humidity_2m) ? current.relative_humidity_2m : null, wind: current.wind_speed_10m },
    days, hours };
}

export function useWeather(enabled: boolean) {
  return useRefreshableData<Weather | null>(enabled, forecast, () => null);
}

export function weatherKind(code: number) {
  if (code === 0) return { label: 'Ясно', icon: 'sun' } as const;
  if (code === 1 || code === 2) return { label: 'Переменная облачность', icon: 'mixed' } as const;
  if (code === 45 || code === 48) return { label: 'Туман', icon: 'fog' } as const;
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return { label: 'Снег', icon: 'snow' } as const;
  if (code >= 95) return { label: 'Гроза', icon: 'storm' } as const;
  if (code >= 51) return { label: 'Дождь', icon: 'rain' } as const;
  return { label: 'Облачно', icon: 'cloud' } as const;
}

export function temperature(value: number) {
  const rounded = Math.round(value);
  return `${rounded > 0 ? '+' : ''}${rounded}°`;
}

export function clothingAdvice(feels: number, code: number, wind: number) {
  const clothes = feels <= -25 ? 'Термобельё, тёплый пуховик, шарф, варежки и зимние сапоги.'
    : feels <= -10 ? 'Зимняя куртка, шапка, перчатки и тёплая обувь.'
    : feels <= 2 ? 'Тёплая куртка, шапка и закрытая обувь.'
    : feels <= 12 ? 'Куртка поверх свитера и закрытая обувь.'
    : feels <= 22 ? 'Лёгкая куртка для утра и удобная обувь.'
    : 'Лёгкая одежда и головной убор от солнца.';
  const kind = weatherKind(code).icon;
  if (kind === 'rain' || kind === 'storm') return clothes + ' Возьми дождевик или зонт.';
  if (kind === 'snow') return clothes + ' Лучше выбрать обувь с нескользящей подошвой.';
  if (wind >= 8) return clothes + ' Ветер сильный, пригодится капюшон.';
  return clothes;
}
