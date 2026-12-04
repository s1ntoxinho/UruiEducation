import { Platform } from 'react-native';
import { miniAppHeaders, miniAppOrigin } from './telegramMiniApp';
import { homework, localDay } from './demo';
import type { CalendarAction, DemoState, HomeworkAssignment, Route } from './demo';

export type TutorReply = {
  text: string;
  source: 'planner' | 'demo' | 'gigachat' | 'identity';
  action?: { label: string; route: Route };
  exercise?: 'fraction' | 'stress';
  calendarChange?: CalendarAction;
};
export type TutorTurn = { question: string; reply: TutorReply };

type Shortcut = Pick<NonNullable<TutorReply['action']>, 'label' | 'route'>;
const plan = (text: string, action: Shortcut): TutorReply => ({ text, source: 'planner', action });
const demo = (text: string, exercise?: TutorReply['exercise']): TutorReply => ({ text, source: 'demo', exercise });
const memoryRequest = /^(?:пожалуйста,?\s+)?(?:запомни(?=$|[\s:,—-])|что ты (?:обо мне помнишь|помнишь обо мне|запомнил)|покажи (?:мои )?(?:заметки|память)|забудь вс[её]|очисти память)/i;
const practice: Shortcut = { label: 'Пройти проверку по дробям', route: 'homework' };

const fractionHint = demo('Представь шоколадку, разделённую на 5 равных долей. Знаменатель 5 показывает, сколько долей в целом. Если складываем доли одного размера, складываем только числители.\n\nПопробуй: сколько будет 1/5 + 2/5? Отправь ответ дробью.', 'fraction');
const stressHint = demo('Подбери однокоренное слово, в котором сомнительный гласный окажется под ударением. Например: вода́ → во́ды. Теперь попробуй подобрать проверочное слово к «леса́».', 'stress');
const readingHint = demo('Читай по одному небольшому отрывку. После каждого остановись и спроси себя: что изменилось для Жилина и какое решение он принял?\n\nНачни с одного абзаца. Если трудно понять фразу, пришли её сюда, и разберём её вместе.');
const englishHint = demo('Прочитай слова вслух по два-три раза, затем закрой список и назови их по памяти. Потом составь одно предложение о своём дне: I get up at seven.\n\nПришли предложение сюда — проверю и подскажу, что поправить.');
const historyHint = demo('Раздели §12 на три части: кто правил, что изменилось, чем закончилось. Перескажи по одному пункту, а я подскажу, что добавить.\n\nНачни с первого пункта — пришли его сюда.');
const worldHint = demo('Выбери три разных листа и положи их между страницами книги на сутки. Подпиши, с какого дерева каждый лист.\n\nПришли названия деревьев — помогу оформить подписи для гербария.');

const assignmentHints: Record<HomeworkAssignment['id'], TutorReply> = {
  math: fractionHint,
  russian: stressHint,
  reading: readingHint,
  english: englishHint,
  history: historyHint,
  world: worldHint,
};

export function homeworkHelp(assignment: HomeworkAssignment): TutorTurn {
  return {
    question: `Помоги с заданием по предмету «${assignment.title}». ${assignment.detail}`,
    reply: assignmentHints[assignment.id],
  };
}

function fromPlanner(question: string, data: DemoState): TutorReply | null {
  if (/^(?:какие(?: у меня)? поручения|(?:покажи |мои |семейные )?поручения|что (?:мне )?поручи[л]|задани[еяй] от (?:мам|пап|родител)|дела дома|семейные задачи)/i.test(question)) {
    const states = { open: 'в работе', submitted: 'выполнено', confirmed: 'выполнено' };
    const tasks = data.familyTasks.map(task => `• ${task.title} · ${states[task.status]}`);
    return plan(tasks.length ? `Вот семейные поручения:\n\n${tasks.join('\n')}` : 'Поручений пока нет.',
      { label: 'Открыть семью', route: 'family' });
  }
  if (/^(?:что задали|домашк\S*|домашнее задание|какая домашка|какие задания (?:задали|из дневника)|покажи.*домаш)/i.test(question)) {
    const subject = question.match(/математик|русск|литератур|английск|истори|окружающ/)?.[0];
    const assignments = homework.filter(task => !subject || task.title.toLowerCase().includes(subject));
    const lines = assignments.map(task => `• ${task.title}: ${task.short}${data.taskCompletions.includes(task.id) ? ' · готово' : ''}`);
    return plan(`Вот задания из демонстрационного дневника:\n\n${lines.join('\n')}`,
      { label: 'Открыть домашку', route: 'homework' });
  }
  const asksDay = /\b(?:сегодня|завтра)\b/.test(question);
  const asksPlan = /план|расписан|календар|урок|дел[ао]|занима|займ|занят|событ/.test(question);
  const calendarRequest = /^(?:(?:покажи |открой |мо[её] )?(?:расписание|календарь)|какие (?:у меня )?уроки|план (?:на )?(?:дня|день))/i.test(question)
    || (asksDay && asksPlan && !/как дела|как ты|как жизнь/.test(question));
  if (calendarRequest) {
    const tomorrow = question.includes('завтра');
    const date = localDay(tomorrow ? 1 : 0);
    const family = /семейн/.test(question);
    const school = /школьн|урок/.test(question);
    const source = family === school ? undefined : family ? 'family' : 'school';
    const events = data.events
      .filter(event => event.date === date && (!source || event.source === source))
      .sort((a, b) => a.time.localeCompare(b.time));
    const items = events.map(event => `• ${event.allDay ? 'Весь день' : event.time} — ${event.title} (${event.source === 'school' ? 'школа' : 'семья'})`);
    return plan(items.length ? `${tomorrow ? 'Завтра' : 'Сегодня'} в календаре:\n\n${items.join('\n')}` : 'На этот день событий пока нет.',
      { label: 'Открыть календарь', route: 'calendar' });
  }
  return null;
}

function checkFraction(question: string, previous?: TutorTurn): TutorReply | null {
  if (previous?.reply.exercise !== 'fraction') return null;
  const answer = question.match(/^\s*(\d{1,3})\s*\/\s*(\d{1,3})\s*[.!]?\s*$/);
  if (!answer) return null;
  const numerator = Number(answer[1]);
  const denominator = Number(answer[2]);
  if (denominator > 0 && numerator * 5 === 3 * denominator) {
    return { ...demo('Верно! 1/5 + 2/5 = 3/5. Размер долей не изменился: мы сложили только числители.'), action: practice };
  }
  return demo('Доли одинакового размера — по одной пятой. Знаменатель остаётся 5. Посчитай, сколько пятых будет, если к одной прибавить ещё две.', 'fraction');
}

function checkStress(question: string, previous?: TutorTurn): TutorReply | null {
  if (previous?.reply.exercise !== 'stress') return null;
  const answer = question.trim().replace(/[\u0301.!?]/g, '');
  if (!/^л[еи]с[а-яё]*$/.test(answer)) return null;
  return /^(лес|лесе|лесом)$/.test(answer)
    ? demo('Верно, «лес». В этом слове один слог, и «е» под ударением. Теперь попробуй применить этот способ к первому слову из упражнения.')
    : demo('Скажи «леса́» так, будто речь об одном лесе. В каком слове «е» слышится отчётливо?', 'stress');
}

function builtInHint(question: string, previous: TutorTurn | undefined, providerBusy: boolean): TutorReply {
  if (/дроб|знаменател|числител|\d+\s*\/\s*\d+/.test(question)
      || (previous?.reply.exercise === 'fraction' && /почему|объясни|подсказ|не понял/.test(question))) return fractionHint;
  if (/безударн|проверочн/.test(question)) return stressHint;
  if (/кавказск.*пленник/.test(question)) return readingHint;
  if (previous?.reply === readingHint) return demo('Найди в отрывке слово, которое обозначает действие. Кто его совершает и что из-за этого меняется? Если затрудняет конкретное слово, выдели его отдельно.');
  return demo(providerBusy
    ? 'GigaChat сейчас недоступен. Я могу подсказать про дроби и безударные гласные, показать расписание или домашку.'
    : 'В деморежиме я объясняю дроби и безударные гласные, показываю расписание, домашку и поручения. С подключённым GigaChat смогу помочь и с другими темами.');
}

function recentStudyMessages(history: TutorTurn[]) {
  return history.filter(turn => turn.reply.source === 'gigachat' || turn.reply.source === 'identity').slice(-10).flatMap(turn => [
    { role: 'user', text: turn.question },
    { role: 'assistant', text: turn.reply.text },
  ]);
}

const isoDay = /^\d{4}-\d{2}-\d{2}$/;
const clock = /^(?:[01]\d|2[0-3]):[0-5]\d$/;

/** Accepts only a calendar change the app can apply without asking questions. */
function asCalendarChange(value: unknown): CalendarAction | undefined {
  if (!value || typeof value !== 'object') return undefined;
  const change = value as Record<string, unknown>;
  const title = typeof change.title === 'string' ? change.title.trim() : '';
  if (!title || title.length > 70) return undefined;
  if (change.action === 'add') {
    if (typeof change.date !== 'string' || !isoDay.test(change.date)
      || typeof change.time !== 'string' || !clock.test(change.time)) return undefined;
    const source = change.source === 'school' ? 'school' : 'family';
    return { action: 'add', date: change.date, time: change.time, title, source };
  }
  if (change.action === 'move') {
    if (typeof change.date !== 'string' || !isoDay.test(change.date)
      || typeof change.time !== 'string' || !clock.test(change.time)) return undefined;
    const from = typeof change.from === 'string' && isoDay.test(change.from) ? change.from : undefined;
    return { action: 'move', title, date: change.date, time: change.time, from };
  }
  if (change.action === 'remove') {
    const date = typeof change.date === 'string' && isoDay.test(change.date) ? change.date : undefined;
    return { action: 'remove', title, date };
  }
  return undefined;
}

export async function getTutorReply(message: string, history: TutorTurn[], data: DemoState): Promise<TutorReply> {
  const question = message.toLowerCase();
  const previous = history.at(-1);
  const local = memoryRequest.test(question) ? null
    : fromPlanner(question, data) ?? checkFraction(question, previous) ?? checkStress(question, previous);
  if (local) return local;

  const origin = miniAppOrigin();
  const endpoint = origin ? new URL('/api/study-chat', origin).toString()
    : process.env.EXPO_PUBLIC_STUDY_CHAT_URL
      || (Platform.OS === 'web' ? 'http://127.0.0.1:8765/api/study-chat' : undefined);
  let providerBusy = false;
  if (endpoint) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 45_000);
    try {
      const response = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...miniAppHeaders() },
        body: JSON.stringify({
          messages: [...(origin ? [] : recentStudyMessages(history)), { role: 'user', text: message }],
          calendar: data.events.slice(0, 80).map(event => ({
            date: event.date, time: event.time, title: event.title, source: event.source,
          })),
        }),
        signal: controller.signal,
      });
      if (response.ok) {
        const payload: { answer?: unknown; source?: unknown; calendarChange?: unknown } = await response.json();
        if (typeof payload.answer === 'string' && payload.answer.trim()) {
          const calendarChange = asCalendarChange(payload.calendarChange);
          const text = payload.answer.trim();
          if (payload.source === 'privacy') return demo(text);
          if (payload.source === 'identity') return { text, source: 'identity' };
          return calendarChange
            ? { text, source: 'gigachat', calendarChange, action: { label: 'Открыть календарь', route: 'calendar' } }
            : { text, source: 'gigachat' };
        }
        providerBusy = true;
      } else {
        const error: { error?: unknown } = await response.json();
        if (error.error === 'telegram_login_required') {
          return demo('Открой Уруй из чата бота в Telegram, чтобы написать учебному помощнику.');
        }
        if (error.error === 'telegram_registration_required') {
          return demo('Сначала нажми «Старт» в чате Уруя и выбери роль. Затем открой приложение снова.');
        }
        if (error.error === 'provider_rate_limited') {
          return demo('Достигнут лимит запросов к GigaChat. Попробуй чуть позже. Расписание и домашка доступны.');
        }
        providerBusy = error.error !== 'not_configured';
      }
    } catch {
      providerBusy = true;
    } finally {
      clearTimeout(timeout);
    }
  }

  return builtInHint(question, previous, providerBusy);
}
