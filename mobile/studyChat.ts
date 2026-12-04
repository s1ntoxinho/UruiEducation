import { Platform } from 'react-native';
import { miniAppHeaders, miniAppOrigin } from './telegramMiniApp';
import { homework, localDay } from './demo';
import type { DemoState, HomeworkAssignment, Route } from './demo';

export type TutorReply = {
  text: string;
  source: 'planner' | 'demo' | 'gigachat';
  action?: { label: string; route: Route };
  exercise?: 'fraction' | 'stress';
};
export type TutorTurn = { question: string; reply: TutorReply };

type Shortcut = Pick<NonNullable<TutorReply['action']>, 'label' | 'route'>;
const plan = (text: string, action: Shortcut): TutorReply => ({ text, source: 'planner', action });
const demo = (text: string, exercise?: TutorReply['exercise']): TutorReply => ({ text, source: 'demo', exercise });
const practice: Shortcut = { label: 'Пройти проверку по дробям', route: 'homework' };

const fractionHint = demo('Представь шоколадку, разделённую на 5 равных долей. Знаменатель 5 показывает, сколько долей в целом. Если складываем доли одного размера, складываем только числители.\n\nПопробуй: сколько будет 1/5 + 2/5? Отправь ответ дробью.', 'fraction');
const stressHint = demo('Подбери однокоренное слово, в котором сомнительный гласный окажется под ударением. Например: вода́ → во́ды. Теперь попробуй подобрать проверочное слово к «леса́».', 'stress');
const readingHint = demo('Читай по одному небольшому отрывку. После каждого остановись и спроси себя: что изменилось для Жилина и какое решение он принял?\n\nНачни с одного абзаца. Если трудно понять фразу, пришли её сюда, и разберём её вместе.');

const assignmentHints: Record<HomeworkAssignment['id'], TutorReply> = {
  math: fractionHint,
  russian: stressHint,
  reading: readingHint,
};

export function homeworkHelp(assignment: HomeworkAssignment): TutorTurn {
  return {
    question: `Помоги с заданием по предмету «${assignment.title}». ${assignment.detail}`,
    reply: assignmentHints[assignment.id],
  };
}

function fromPlanner(question: string, data: DemoState): TutorReply | null {
  if (/(поручени|поручи[л]|задани[еяй] от (мам|пап|родител)|дела дома|семейн.*зада)/i.test(question)) {
    const states = { open: 'в работе', submitted: 'выполнено', confirmed: 'выполнено' };
    const tasks = data.familyTasks.map(task => `• ${task.title} · ${states[task.status]}`);
    return plan(tasks.length ? `Вот семейные поручения:\n\n${tasks.join('\n')}` : 'Поручений пока нет.',
      { label: 'Открыть семью', route: 'family' });
  }
  if (/что задали|^(домашк|домашнее задание)|какая домашк|какие.*зада(ния|ли)|покажи.*домаш/i.test(question)) {
    const subject = question.match(/математик|русск|литератур/)?.[0];
    const assignments = homework.filter(task => !subject || task.title.toLowerCase().includes(subject));
    const lines = assignments.map(task => `• ${task.title}: ${task.short}${data.taskCompletions.includes(task.id) ? ' · готово' : ''}`);
    return plan(`Вот задания из демонстрационного дневника:\n\n${lines.join('\n')}`,
      { label: 'Открыть домашку', route: 'homework' });
  }
  if (/расписани|календар|что (у меня )?(сегодня|завтра)|какие.*урок|план.*д(ня|ень)/i.test(question)) {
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
  const lastLocal = history.map(turn => turn.reply.source).findLastIndex(source => source !== 'gigachat');
  return history.slice(lastLocal + 1).slice(-4).flatMap(turn => [
    { role: 'user', text: turn.question },
    { role: 'assistant', text: turn.reply.text },
  ]);
}

export async function getTutorReply(message: string, history: TutorTurn[], data: DemoState): Promise<TutorReply> {
  const question = message.toLowerCase();
  const previous = history.at(-1);
  const local = fromPlanner(question, data) ?? checkFraction(question, previous) ?? checkStress(question, previous);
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
        body: JSON.stringify({ messages: [...recentStudyMessages(history), { role: 'user', text: message }] }),
        signal: controller.signal,
      });
      if (response.ok) {
        const payload: { answer?: unknown; source?: unknown } = await response.json();
        if (typeof payload.answer === 'string' && payload.answer.trim()) {
          if (payload.source === 'privacy') return demo(payload.answer.trim());
          return { text: payload.answer.trim(), source: 'gigachat' };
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
