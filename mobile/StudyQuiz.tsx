import { LinearGradient } from 'expo-linear-gradient';
import { ArrowRight, Check, Lightbulb, X } from 'lucide-react-native';
import { useEffect, useRef, useState } from 'react';
import type { ComponentRef } from 'react';
import { ActivityIndicator, Modal, ScrollView, StyleSheet, useWindowDimensions, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { ArrivingIllustration } from './Illustration';
import { MotionPressable, Reveal } from './motion';
import { practiceSummary } from './practice';
import type { PracticeResult } from './practice';
import { Text } from './Typography';
import { palette as c } from './theme';
import { loadQuiz } from './appQuiz';
import type { AppQuiz } from './appQuiz';
import type { StudyReport } from './demo';

export function StudyQuiz({ token, close, done }: { token: string; close: () => void; done: (report: StudyReport) => void }) {
  const [quiz, setQuiz] = useState<AppQuiz>();
  const [error, setError] = useState('');
  const [generation, setGeneration] = useState(0);
  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 52000);
    loadQuiz(token, controller.signal).then(
      generated => { if (active) setQuiz(generated); },
      failure => { if (active) setError(failure.message); },
    ).finally(() => clearTimeout(timer));
    return () => { active = false; clearTimeout(timer); controller.abort(); };
  }, [token, generation]);

  return (
    <Modal visible animationType="fade" transparent onRequestClose={close}>
      <SafeAreaView style={q.backdrop}>
        <View style={q.sheet} accessibilityViewIsModal>
          <LinearGradient colors={['#F6FAFF', '#EDF5FF', '#F6FAFF']} style={StyleSheet.absoluteFill} />
          {quiz ? <Questions quiz={quiz} done={done} close={close} />
            : <>
              <View style={q.top}><Close onPress={close} /></View>
              <View style={q.wait} accessibilityLiveRegion="polite">
                <ArrivingIllustration kind="chatMascot" size={120} />
                <Text accessibilityRole="header" style={q.title}>{error ? 'Тест пока не готов' : 'Уруй готовит вопросы'}</Text>
                {error ? <Text style={q.centerCopy}>{error}</Text> : <ActivityIndicator color={c.brand} />}
                {error && <Next label="Попробовать снова" onPress={() => { setError(''); setGeneration(value => value + 1); }} />}
              </View>
            </>}
        </View>
      </SafeAreaView>
    </Modal>
  );
}

function Questions({ quiz, close, done }: { quiz: AppQuiz; close: () => void; done: (report: StudyReport) => void }) {
  const [results, setResults] = useState<PracticeResult[]>([]);
  const [round, setRound] = useState<'question' | 'retry'>('question');
  const [selected, setSelected] = useState<number | null>(null);
  const [checked, setChecked] = useState(false);
  const [first, setFirst] = useState<number | null>(null);
  const [hint, setHint] = useState(false);
  const [help, setHelp] = useState(0);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const { height } = useWindowDimensions();
  const tall = height >= 740;
  const index = results.length;
  const finished = index === quiz.questions.length;
  const item = quiz.questions[index];
  const retry = round === 'retry';
  const question = retry ? item?.retry : item;
  const right = selected === question?.correct;
  const progress = index / quiz.questions.length;
  const summary = practiceSummary(results);

  function changeStep() {
    setSelected(null);
    setChecked(false);
    setHint(false);
    scroll.current?.scrollTo({ y: 0, animated: false });
  }

  function next() {
    if (selected === null) return;
    if (!checked) { setChecked(true); return; }
    if (!retry && !right) {
      setFirst(selected);
      setRound('retry');
      changeStep();
      return;
    }
    const updated = [...results, {
      firstAnswer: first ?? selected, firstCorrect: !retry && right, improved: retry && right,
      repeatAnswer: retry ? selected : undefined, help: help + Number(retry), followUps: Number(retry),
    }];
    setResults(updated);
    setRound('question');
    setFirst(null);
    setHelp(0);
    changeStep();
    if (updated.length === quiz.questions.length) {
      done({ answers: updated.map(entry => entry.firstAnswer), score: practiceSummary(updated).understood,
        completedAt: new Date().toISOString(), practice: updated, quiz });
    }
  }

  const label = finished ? 'Готово' : !checked ? 'Проверить' : !retry && !right ? 'Похожее задание'
    : index === quiz.questions.length - 1 ? 'Посмотреть результат' : 'Следующий вопрос';

  return (
    <>
      <View style={q.top}>
        <Close onPress={close} />
        <View style={q.track} accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: quiz.questions.length, now: index }}>
          <View style={[q.fill, { width: `${progress * 100}%` }]} />
        </View>
        <Text style={q.counter}>{finished ? index : index + 1}/{quiz.questions.length}</Text>
      </View>
      <ScrollView ref={scroll} style={q.scroll} contentContainerStyle={[q.content, tall && q.contentTall]}>
        <Reveal key={`${index}-${round}`} style={q.step}>
          <View style={q.meta}><Text style={q.metaText}>{quiz.grade}-й класс · {quiz.source === 'sample' ? 'Демотренировка' : quiz.scope === 'demo' ? 'Демодневник' : 'Темы из дневника'}</Text></View>
          <Text accessibilityRole="header" style={q.title}>{finished ? 'Проверка пройдена!' : retry ? 'Попробуй похожее' : 'Выбери верный ответ'}</Text>
          <View style={[q.art, tall && q.artTall]}>
            <View style={[q.halo, tall && q.haloTall]} />
            <ArrivingIllustration kind={finished ? 'gift' : 'chatMascot'} size={tall ? 164 : 124} />
          </View>
          {finished ? <>
            <Text style={q.prompt}>Понято {summary.understood} из {quiz.questions.length}</Text>
            <View style={q.summary}>
              <Text style={q.centerCopy}>Самостоятельность · {summary.independence}%</Text>
              <Text style={q.centerCopy}>Подсказки · {summary.help}   Повторы · {summary.followUps}</Text>
            </View>
            <Text style={q.centerCopy}>Результат сохранён в разделе «Семья».</Text>
          </> : question && <>
            <Text style={q.subject}>{item.subject} · {item.topic}</Text>
            <Text accessibilityRole="header" style={q.prompt}>{question.prompt}</Text>
            <View accessibilityRole="radiogroup" accessibilityLabel="Варианты ответа" style={q.grid}>
              {[0, 2].map(start => <View key={start} style={q.row}>
                {question.choices.slice(start, start + 2).map((choice, offset) => {
                  const position = start + offset;
                  const picked = position === selected;
                  const good = checked && position === question.correct;
                  return (
                    <MotionPressable accessibilityRole="radio" aria-checked={picked} key={choice} disabled={checked}
                      onPress={() => setSelected(position)}
                      style={[q.choice, picked && q.selected, good && q.correct, checked && picked && !right && q.incorrect]}>
                      <Text style={q.choiceText}>{choice}</Text>
                      {good && <Check size={16} color={c.brandDark} />}
                    </MotionPressable>
                  );
                })}
              </View>)}
            </View>
            {!checked && !hint && <MotionPressable accessibilityRole="button" style={q.hintButton} onPress={() => { setHint(true); setHelp(help + 1); }}>
              <Lightbulb size={16} color={c.brandDark} /><Text style={q.hintText}>Подсказка</Text>
            </MotionPressable>}
            {!checked && hint && <Text accessibilityLiveRegion="polite" style={q.centerCopy}>{retry ? item.retryHint : item.hint}</Text>}
            {checked && <View style={[q.feedback, right ? q.correct : q.incorrect]} accessibilityLiveRegion="polite">
              <Text style={q.feedbackTitle}>{right ? 'Верно!' : 'Разберём ошибку'}</Text>
              <Text style={q.feedbackText}>{retry ? item.retryExplanation : (!right && selected !== null && item.errors?.[selected]) || item.explanation}</Text>
            </View>}
          </>}
        </Reveal>
      </ScrollView>
      <View style={q.footer}>
        <Next label={label} disabled={!finished && selected === null} onPress={finished ? close : next} />
      </View>
    </>
  );
}

function Next({ label, onPress, disabled = false }: { label: string; onPress: () => void; disabled?: boolean }) {
  return <MotionPressable accessibilityRole="button" onPress={onPress} disabled={disabled} style={[q.next, disabled && q.disabled]}>
    <Text style={q.nextText}>{label}</Text><ArrowRight size={19} color={c.surface} />
  </MotionPressable>;
}

function Close({ onPress }: { onPress: () => void }) {
  return <MotionPressable accessibilityRole="button" accessibilityLabel="Закрыть тест" onPress={onPress} style={q.close}>
    <X color={c.brandDark} size={22} />
  </MotionPressable>;
}

const q = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: 'rgba(12, 32, 62, 0.48)', alignItems: 'center', justifyContent: 'center', padding: 7 },
  sheet: { width: '100%', maxWidth: 510, flex: 1, maxHeight: 835, overflow: 'hidden', borderRadius: 30,
    backgroundColor: '#F6FAFF', borderWidth: 1, borderColor: '#D5E3F8' },
  top: { flexDirection: 'row', alignItems: 'center', gap: 11, paddingHorizontal: 16, paddingTop: 10, paddingBottom: 2 },
  close: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center', borderRadius: 16, backgroundColor: '#E4EEFC' },
  track: { flex: 1, height: 9, backgroundColor: '#D7E6FB', borderRadius: 8, overflow: 'hidden' },
  fill: { height: '100%', backgroundColor: '#4A82DA', borderRadius: 8 },
  counter: { color: c.brandDark, fontSize: 13, fontWeight: '900' },
  scroll: { flex: 1 },
  content: { flexGrow: 1, justifyContent: 'center', paddingHorizontal: 16, paddingBottom: 8, paddingTop: 6 },
  contentTall: { justifyContent: 'flex-start', paddingTop: 28 },
  step: { alignItems: 'center', gap: 8, width: '100%' },
  meta: { backgroundColor: '#E7EFFB', borderRadius: 15, paddingHorizontal: 12, paddingVertical: 5 },
  metaText: { fontSize: 12, fontWeight: '800', color: c.brandDark, textAlign: 'center' },
  title: { textAlign: 'center', fontSize: 25, lineHeight: 30, letterSpacing: -0.6, fontWeight: '900', color: c.ink },
  art: { width: 158, height: 139, alignItems: 'center', justifyContent: 'center' },
  artTall: { width: 214, height: 200, marginVertical: 6 },
  halo: { position: 'absolute', width: 136, height: 104, borderRadius: 60, backgroundColor: '#DCEBFF' },
  haloTall: { width: 178, height: 143, borderRadius: 80 },
  subject: { color: c.brandDark, fontSize: 12, fontWeight: '800', textAlign: 'center' },
  prompt: { fontSize: 20, lineHeight: 25, color: c.ink, textAlign: 'center', fontWeight: '800' },
  grid: { width: '100%', gap: 7 },
  row: { flexDirection: 'row', gap: 7 },
  choice: { flex: 1, flexBasis: 0, minHeight: 49, flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: 4,
    paddingVertical: 8, paddingHorizontal: 8, borderWidth: 1, borderColor: '#D6E4F9', backgroundColor: c.surface, borderRadius: 18 },
  selected: { backgroundColor: '#D5E6FF', borderColor: '#4A82DA', borderWidth: 2 },
  correct: { backgroundColor: '#D9F1EC', borderColor: '#8DBDAD' },
  incorrect: { backgroundColor: '#FBE9DF', borderColor: '#E9B49A' },
  choiceText: { color: c.ink, fontSize: 14, lineHeight: 18, fontWeight: '800', textAlign: 'center', flexShrink: 1 },
  hintButton: { flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: 38, paddingHorizontal: 12 },
  hintText: { color: c.brandDark, fontSize: 13, fontWeight: '800' },
  centerCopy: { color: c.secondary, fontSize: 14, lineHeight: 19, textAlign: 'center' },
  feedback: { alignSelf: 'stretch', padding: 9, borderRadius: 14, gap: 2, borderWidth: 1 },
  feedbackTitle: { color: c.ink, fontSize: 14, fontWeight: '900' },
  feedbackText: { color: c.ink, fontSize: 13, lineHeight: 18 },
  footer: { paddingHorizontal: 16, paddingTop: 5, paddingBottom: 13 },
  next: { minHeight: 50, paddingHorizontal: 14, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8,
    backgroundColor: '#2361B6', borderRadius: 24 },
  disabled: { backgroundColor: '#657C9E' },
  nextText: { color: c.surface, fontSize: 16, fontWeight: '800' },
  wait: { flex: 1, justifyContent: 'center', alignItems: 'center', padding: 22, gap: 14 },
  summary: { padding: 12, backgroundColor: '#E3EEFF', borderRadius: 17, gap: 5 },
});
