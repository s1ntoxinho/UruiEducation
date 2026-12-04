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
  { id: 'english', title: 'Английский язык', detail: 'Выучить слова по теме «My day», упражнение 5', short: 'Слова по теме «My day»', due: 'К завтра', color: 'done' },
  { id: 'history', title: 'История', detail: 'Пересказ §12 «Древний Рим»', short: '§12, Древний Рим', due: 'К четвергу', color: 'done' },
  { id: 'world', title: 'Окружающий мир', detail: 'Составить гербарий из трёх листьев', short: 'Гербарий из трёх листьев', due: 'К пятнице', color: 'done' },
] as const;

export type HomeworkAssignment = typeof homework[number];

/** Everything is handed in except maths, which the demo solves together with the assistant. */
export const solvedHomework = homework.filter(item => item.id !== 'math').map(item => item.id);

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

/** A calendar change the assistant asks the app to apply to its own event list. */
export type CalendarAction =
  | { action: 'add'; date: string; time: string; title: string; source: 'school' | 'family' }
  | { action: 'move'; title: string; date: string; time: string; from?: string }
  | { action: 'remove'; title: string; date?: string };

const plain = (value: string) => value.trim().toLocaleLowerCase('ru-RU');
const sameName = (left: string, right: string) => {
  const [a, b] = [plain(left), plain(right)];
  return a === b || a.includes(b) || b.includes(a);
};

export function applyCalendarAction(state: DemoState, change: CalendarAction): DemoState {
  const match = (title: string, date?: string) =>
    state.events.find(event => sameName(event.title, title) && (!date || event.date === date));
  if (change.action === 'add') {
    if (match(change.title, change.date) && state.events.some(event =>
      event.date === change.date && event.time === change.time && sameName(event.title, change.title))) return state;
    const event: SchoolEvent = {
      id: 'chat-' + Date.now().toString(36), date: change.date, time: change.time, title: change.title,
      detail: 'Добавлено в чате', source: change.source,
    };
    return { ...state, events: [...state.events, event] };
  }
  if (change.action === 'move') {
    const target = match(change.title, change.from);
    if (!target) return state;
    return {
      ...state,
      events: state.events.map(event => event === target
        ? { ...event, date: change.date, time: change.time, detail: 'Перенесено в чате' } : event),
    };
  }
  const target = match(change.title, change.date);
  if (!target) return state;
  return { ...state, events: state.events.filter(event => event !== target) };
}


const lessonTimes = ['09:00', '10:00', '11:00', '12:00'];
const sectionTimes = ['16:00', '18:00'];

const weekLessons: [string, string][][] = [
  [['Математика', 'Кабинет 204'], ['Русский язык', 'Кабинет 108'], ['Литература', 'Кабинет 112'], ['Английский язык', 'Кабинет 302']],
  [['История', 'Кабинет 210'], ['Окружающий мир', 'Кабинет 205, принести гербарий'], ['Математика', 'Кабинет 204'], ['Физкультура', 'Спортзал, форма']],
  [['Русский язык', 'Кабинет 108'], ['Биология', 'Кабинет 118'], ['Английский язык', 'Кабинет 302'], ['Математика', 'Кабинет 204']],
  [['Литература', 'Кабинет 112'], ['География', 'Кабинет 207'], ['Информатика', 'Кабинет 306'], ['История', 'Кабинет 210']],
  [['Математика', 'Кабинет 204'], ['Русский язык', 'Кабинет 108'], ['Английский язык', 'Кабинет 302'], ['Окружающий мир', 'Кабинет 205']],
  [['Биология', 'Кабинет 118'], ['Литература', 'Кабинет 112'], ['История', 'Кабинет 210'], ['Физкультура', 'Спортзал, форма']],
  [['География', 'Кабинет 207'], ['Информатика', 'Кабинет 306'], ['Математика', 'Кабинет 204'], ['Русский язык', 'Кабинет 108']],
];

const weekSections: [string, string][][] = [
  [['Волейбол', 'Спортзал, возьми форму'], ['Плавание', 'Бассейн «Чолбон», полотенце']],
  [['Футбол', 'Поле у школы, бутсы'], ['Робототехника', 'Кабинет 306, набор и ноутбук']],
  [['Баскетбол', 'Спортзал, форма'], ['Шахматы', 'Кабинет 24, шахматный клуб']],
  [['Теннис', 'Корт «Дьулус», возьми ракетку'], ['Рисование', 'Возьми альбом и краски']],
  [['Волейбол', 'Спортзал, возьми форму'], ['Танцы', 'Актовый зал, форма']],
  [['Футбол', 'Поле у школы, бутсы'], ['Плавание', 'Бассейн «Чолбон», полотенце']],
  [['Баскетбол', 'Спортзал, форма'], ['Шахматы', 'Кабинет 24, шахматный клуб']],
];

/** A week of lessons and sections: four lessons and two sections every day. */
function weekEvents(): SchoolEvent[] {
  return weekLessons.flatMap((lessons, day) => [
    ...lessons.map(([title, detail], index) => ({
      id: `lesson-${day}-${index}`, title, detail, time: lessonTimes[index],
      source: 'school' as const, date: localDay(day),
    })),
    ...weekSections[day].map(([title, detail], index) => ({
      id: `section-${day}-${index}`, title, detail, time: sectionTimes[index],
      source: 'family' as const, date: localDay(day),
    })),
  ]);
}

export function initialDemo(): DemoState {
  return {
    role: 'student',
    taskCompletions: [...solvedHomework],
    familyTasks: [
      { id: 'bag', title: 'Собрать рюкзак', detail: 'Сегодня, до 20:00', status: 'open' },
      { id: 'plants', title: 'Полить цветы', detail: 'Сегодня, до 21:00', status: 'open' },
    ],
    report: null,
    events: weekEvents(),
  };
}

/**
 * Brings a state saved before the demo week existed up to date: the timetable for the next
 * seven days is filled in, events added by the user are kept.
 */
export function withDemoWeek(state: DemoState): DemoState {
  const demo = initialDemo();
  const demoDays = new Set(demo.events.map(event => event.date));
  const kept = state.events.filter(event => !demoDays.has(event.date) || event.detail === 'Добавлено в приложении');
  const additions = demo.events.filter(event => !kept.some(existing => existing.id === event.id && existing.date === event.date));
  const completions = Array.from(new Set([...state.taskCompletions, ...solvedHomework]));
  return { ...state, taskCompletions: completions, events: [...kept, ...additions] };
}
