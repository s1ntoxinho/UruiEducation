import { Platform } from 'react-native';
import { miniAppHeaders, miniAppOrigin } from './telegramMiniApp';
import { questions } from './demo';
import { practice } from './practice';

export type QuizChoice = { prompt: string; choices: readonly string[]; correct: number };
export type QuizQuestion = QuizChoice & {
  topic: string; subject: string; hint: string; explanation: string;
  retry: QuizChoice; retryHint: string; retryExplanation: string;
  errors?: readonly string[];
};
export type AppQuiz = {
  grade: number;
  source: 'gigachat' | 'sample';
  scope: 'demo' | 'diary';
  questions: QuizQuestion[];
};

const extra = ['4/7', 'Дробь больше единицы', '6/8'];
const retryExtra = ['3/9', 'Целое поделили на 11 равных долей', '6/6'];

export const sampleQuiz: AppQuiz = {
  grade: 5,
  source: 'sample',
  scope: 'demo',
  questions: questions.map((question, index) => ({
    ...question,
    choices: [...question.choices, extra[index]],
    subject: 'Математика',
    topic: 'Сложение дробей',
    hint: practice[index].hints[0],
    explanation: question.hint,
    errors: practice[index].errors,
    retry: { ...practice[index].retry, choices: [...practice[index].retry.choices, retryExtra[index]] },
    retryHint: practice[index].retryHint,
    retryExplanation: practice[index].explanation,
  })),
};

export async function loadQuiz(token: string, signal: AbortSignal): Promise<AppQuiz> {
  const base = miniAppOrigin() || process.env.EXPO_PUBLIC_STUDY_CHAT_URL || (Platform.OS === 'web' ? 'http://127.0.0.1:8765' : '');
  if (!base) {
    if (!token) return sampleQuiz;
    throw new Error('Для теста по дневнику нужен адрес сервера Уруя.');
  }
  let response: Response;
  try {
    response = await fetch(new URL('/api/quiz', base).toString(), {
      method: 'POST', signal, headers: {
        'Content-Type': 'application/json', ...miniAppHeaders(),
        ...(token ? { Authorization: 'Bearer ' + token } : {}),
      }, body: '{}',
    });
  } catch {
    if (signal.aborted) throw new Error('Подготовка теста заняла слишком долго. Попробуй снова.');
    if (!token) return sampleQuiz;
    throw new Error('Не удалось связаться с сервером Уруя.');
  }
  const payload = await response.json().catch(() => ({}));
  if (response.ok && payload.source === 'gigachat' && payload.questions?.length === 3) return payload;
  if (!token) return sampleQuiz;
  if (payload.error === 'grant_expired') throw new Error('Обнови связь с Telegram в календаре, чтобы получить темы из дневника.');
  if (payload.error === 'no_covered_topics') throw new Error('В прошлых заданиях пока нет тем для проверки.');
  if (payload.error === 'diary_unavailable') throw new Error('Дневник сейчас недоступен. Попробуй чуть позже.');
  throw new Error('Уруй пока не смог подготовить вопросы по твоим темам. Попробуй ещё раз.');
}
