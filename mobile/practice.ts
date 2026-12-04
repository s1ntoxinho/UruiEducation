export const practice = [
  {
    hints: ['Сравни размеры долей: у обеих дробей они одинаковые.', 'Сложи верхние числа. Нижнее число показывает размер доли и остаётся 7.'],
    errors: ['Когда складываешь седьмые доли, они не превращаются в четырнадцатые. Меняется только число долей.', '', 'Проверь сумму числителей. Здесь берём две доли и ещё три.'],
    retry: { prompt: 'Сколько будет 1/9 + 3/9?', choices: ['4/9', '4/18', '5/9'], correct: 0 },
    retryHint: 'Это девятые доли. К одной прибавь три.',
    explanation: '1/9 + 3/9 = 4/9. Складываем 1 и 3, а 9 оставляем.',
  },
  {
    hints: ['В дроби знаменатель — число под чертой.', 'Спроси себя, на сколько равных частей разделено целое.'],
    errors: ['Сколько долей взяли, показывает числитель. Знаменатель описывает деление целого.', 'Знаменатель был известен ещё до сложения. Он описывает одинаковый размер долей.', ''],
    retry: { prompt: 'Что означает 8 в дроби 3/8?', choices: ['Взято восемь долей', 'Целое поделили на 8 равных долей', 'Взято три из тридцати двух'], correct: 1 },
    retryHint: 'У числа под чертой связь с целым, которое поделили.',
    explanation: '8 — это число равных долей в целом. 3 показывает, сколько долей взяли.',
  },
  {
    hints: ['Сколько одинаковых долей у тебя было? Сколько добавили?', 'Сложи количества долей. Каждая доля всё ещё равна одной восьмой.'],
    errors: ['', 'Размер долей остался тем же. Знаменатель 8 сохраняется.', 'У тебя уже была одна доля. Прибавь её к четырём новым.'],
    retry: { prompt: 'У тебя 2/6 пирога. Дали ещё 3/6. Сколько теперь?', choices: ['3/6', '5/12', '5/6'], correct: 2 },
    retryHint: 'Сложи две и три шестых. Размер доли не меняется.',
    explanation: '2/6 + 3/6 = 5/6. Это пять долей по одной шестой.',
  },
];

export type PracticeResult = {
  firstAnswer: number;
  firstCorrect: boolean;
  improved: boolean;
  repeatAnswer?: number;
  help: number;
  followUps: number;
};

export function practiceSummary(results: PracticeResult[]) {
  const understood = results.filter(result => result.firstCorrect || result.improved).length;
  const help = results.reduce((sum, result) => sum + result.help, 0);
  const followUps = results.reduce((sum, result) => sum + result.followUps, 0);
  const independent = results.reduce((sum, result) => {
    return sum + (result.firstCorrect || result.improved ? Math.max(25, 100 - 25 * (result.help + result.followUps)) : 0);
  }, 0);
  return { understood, help, followUps, independence: Math.round(independent / (results.length || 1)) };
}
