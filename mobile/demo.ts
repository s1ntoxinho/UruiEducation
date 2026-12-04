import type { PracticeResult } from './practice';
import type { AppQuiz } from './appQuiz';

export type Role = 'student' | 'parent';
export type Route = 'today' | 'calendar' | 'assistant' | 'homework' | 'family' | 'weather';
export type FamilyStatus = 'open' | 'submitted' | 'confirmed';
export type SchoolEvent = { id: string; date: string; time: string; allDay?: boolean; title: string; source: 'school' | 'family'; detail: string; icon?: string };
export type FamilyTask = { id: string; title: string; status: FamilyStatus; detail: string; dueDay?: string };
export type StudyReport = { answers: number[]; score: number; completedAt: string; practice?: PracticeResult[]; quiz?: AppQuiz };
export type GiftOffer = { id: string; author: Role; choices: string[] };
export type DemoState = {
  role: Role;
  taskCompletions: string[];
  familyTasks: FamilyTask[];
  events: SchoolEvent[];
  report: StudyReport | null;
  reward?: { title: string; claimed: boolean };
  giftOffer?: GiftOffer;
  giftDraft?: string[];
};

export const homework = [
  { id: 'math', title: 'Математика', detail: 'Сложение дробей с одинаковыми знаменателями', short: 'Сложение обыкновенных дробей', due: 'К завтра', color: 'blue' },
  { id: 'russian', title: 'Русский язык', detail: 'Подобрать проверочные слова к упражнению № 124', short: 'Безударные гласные', due: 'К завтра', color: 'sand' },
  { id: 'reading', title: 'Литература', detail: 'Прочитать рассказ «Кавказский пленник», главы 1–2', short: 'Прочитать главы 1–2', due: 'К пятнице', color: 'done' },
] as const;

export type HomeworkAssignment = typeof homework[number];

export const questions = [
  {
    prompt: 'Сколько будет 2/7 + 3/7?',
    choices: ['5/14', '5/7', '6/7'],
    correct: 1,
    hint: 'У обеих дробей доли одного размера. Складываем 2 и 3, а знаменатель 7 сохраняем.',
  },
  {
    prompt: 'У дробей 1/5 и 3/5 одинаковый знаменатель. Что он показывает?',
    choices: ['Сколько долей взяли', 'Сумму двух дробей', 'На сколько равных долей разделили целое'],
    correct: 2,
    hint: 'Знаменатель показывает, на сколько равных долей разделили целое. Здесь их пять.',
  },
  {
    prompt: 'У тебя 1/8 шоколадки. Тебе дали ещё 4/8. Сколько теперь?',
    choices: ['5/8', '5/16', '4/8'],
    correct: 0,
    hint: 'Размер каждой доли остался 1/8. Всего у тебя 1 + 4 = 5 долей, то есть 5/8.',
  },
];

export const localDay = (delta = 0) => {
  const date = new Date();
  date.setDate(date.getDate() + delta);
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
};

export function dayLabel(offset = 0, withWeekday = false) {
  const date = new Date();
  date.setDate(date.getDate() + offset);
  const label = new Intl.DateTimeFormat('ru-RU', {
    ...(withWeekday ? { weekday: 'long' } : {}),
    day: 'numeric',
    month: 'long',
  }).format(date);
  return label.charAt(0).toUpperCase() + label.slice(1);
}

export function initialDemo(): DemoState {
  return {
    role: 'student',
    taskCompletions: ['reading'],
    familyTasks: [
      { id: 'bag', title: 'Собрать рюкзак', detail: 'Сегодня, до 20:00', status: 'open' },
      { id: 'plants', title: 'Полить цветы', detail: 'Сегодня, до 21:00', status: 'open' },
    ],
    report: null,
    events: [
      { id: 'math', title: 'Математика', detail: 'Кабинет 204', time: '09:00', source: 'school', date: localDay() },
      { id: 'russian', title: 'Русский язык', detail: 'Кабинет 108', time: '10:00', source: 'school', date: localDay() },
      { id: 'robotics', title: 'Робототехника', detail: 'Подготовь набор и ноутбук', time: '16:00', source: 'school', date: localDay() },
      { id: 'dinner', title: 'Семейный ужин', detail: 'Дома', time: '19:00', source: 'family', date: localDay() },
      { id: 'english', title: 'Английский язык', detail: 'Кабинет 302', time: '09:00', source: 'school', date: localDay(1) },
      { id: 'training', title: 'Тренировка', detail: 'Возьми спортивную форму', time: '17:00', source: 'family', date: localDay(1) },
    ],
  };
}
