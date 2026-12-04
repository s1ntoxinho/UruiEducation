import { Platform } from 'react-native';
import { miniAppOrigin } from './telegramMiniApp';
import defaults from './academic-calendar.json';

export type SchoolPeriod = {
  title: string; start: string; end: string; source: string; sourceLabel: string; quarter?: number; confirmed?: boolean;
};
export type AcademicCalendar = { vacations: SchoolPeriod[]; holidays: SchoolPeriod[] };
export type ActStatus = { status: 'confirmed' | 'possible' | 'below_risk' | 'unknown'; message: string; source: string; rulesSource?: string };

export const demoGrade = 5;

export function recommendedCalendar(grade: number): AcademicCalendar {
  return {
    vacations: defaults.vacations.filter(period => !period.grades || period.grades.includes(grade)).map(period => ({
      ...period, source: defaults.source, sourceLabel: defaults.sourceLabel, confirmed: false,
    })),
    holidays: defaults.holidays.map(period => ({
      ...period, source: defaults.holidaySource, sourceLabel: 'Федеральный праздник',
    })),
  };
}

export function yakutskDay() {
  const values = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Yakutsk', year: 'numeric', month: '2-digit', day: '2-digit' })
    .formatToParts(new Date());
  const part = (type: string) => values.find(value => value.type === type)?.value;
  return `${part('year')}-${part('month')}-${part('day')}`;
}

export function periodDate(day: string) {
  return new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short' }).format(new Date(day + 'T12:00:00'));
}

export function schoolDateRange(period: SchoolPeriod) {
  return period.start === period.end ? periodDate(period.start) : `${periodDate(period.start)} — ${periodDate(period.end)}`;
}

export async function getSchoolData<T>(path: '/api/school-calendar' | '/api/act-status', grade: number, signal?: AbortSignal): Promise<T | null> {
  const chat = miniAppOrigin() || process.env.EXPO_PUBLIC_STUDY_CHAT_URL;
  const base = chat || (Platform.OS === 'web' ? 'http://127.0.0.1:8765/' : null);
  if (!base) return null;
  try {
    const url = new URL(path, base);
    url.searchParams.set('grade', String(grade));
    const response = await fetch(url.toString(), { signal });
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}

export const actAnnouncement = defaults.actRules.announcements;
export const actRules = defaults.actRules.source;
