import AsyncStorage from '@react-native-async-storage/async-storage';
import {
  ArrowRight, Check, ChevronRight, Clock3, GraduationCap, LogIn, MessageCircleQuestionMark, Plus,
} from 'lucide-react-native';
import type { LucideIcon } from 'lucide-react-native';
import { useEffect, useRef, useState } from 'react';
import type { ComponentRef } from 'react';
import { Animated, Linking, Pressable, ScrollView, StatusBar, useWindowDimensions, View } from 'react-native';
import { Text, TextInput, Typography } from './Typography';
import type { StyleProp, ViewStyle } from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';
import { Assistant, useStudyChat } from './Assistant';
import { BrandLogo } from './BrandLogo';
import { applyCalendarAction, homework, initialDemo, localDay, questions, withDemoWeek } from './demo';
import type { DemoState, FamilyTask, HomeworkAssignment, Role, Route, SchoolEvent, StudyReport } from './demo';
import { actAnnouncement, actRules, demoGrade, getSchoolData, recommendedCalendar, yakutskDay } from './schoolCalendar';
import type { AcademicCalendar, ActStatus } from './schoolCalendar';
import { practice, practiceSummary } from './practice';
import type { PracticeResult } from './practice';
import { StudyQuiz } from './StudyQuiz';
import { CalendarScreen } from './CalendarScreen';
import { PageHeading } from './PageHeading';
import { ConditionArt, getGoals, GoalDetails, HomeScreen, WeatherScreen, WelcomeScreen } from './Experience';
import { ArrivingIllustration, Illustration } from './Illustration';
import type { IllustrationKind } from './Illustration';
import { MotionPressable, Reveal, useAnimatedProgress } from './motion';
import { palette as c, styles as s } from './theme';
import { TourOverlay, TourTarget, TourTargets, tours } from './Tour';
import type { TourAnchor } from './Tour';
import { useWeather } from './weather';
import { showMiniApp } from './telegramMiniApp';
import { RefreshButton, RefreshScrollView, UruiLoader } from './Refresh';
import { useRefreshableData } from './refreshableData';

const storageKey = 'urui-mobile-demo-v1';
const entryKey = 'urui-mobile-entry-v1';
const eventsKey = 'urui-mobile-events-v3';
const tourKey = (role: Role) => 'urui-mobile-tour-v1-' + role;
const fetchSchoolCalendar = (signal: AbortSignal) => getSchoolData<AcademicCalendar>('/api/school-calendar', demoGrade, signal);
const routes: { id: Route; label: string; art: IllustrationKind }[] = [
  { id: 'today', label: 'Главная', art: 'home' },
  { id: 'calendar', label: 'Календарь', art: 'calendar' },
  { id: 'assistant', label: 'Чат бот', art: 'chatMascot' },
  { id: 'homework', label: 'Задания', art: 'book' },
  { id: 'family', label: 'Семья', art: 'family' },
];

const tones = {
  blue: { color: c.brandDark, fill: c.blueLight },
  done: { color: c.done, fill: c.doneLight },
  sand: { color: c.sand, fill: c.sandLight },
  orange: { color: c.orange, fill: c.orangeLight },
};
type Tone = keyof typeof tones;

function Button({ label, press, secondary = false, disabled = false, icon: Icon }: {
  label: string; press: () => void; secondary?: boolean; disabled?: boolean; icon?: LucideIcon;
}) {
  const color = secondary ? c.brandDark : c.surface;
  return (
    <MotionPressable accessibilityRole="button" disabled={disabled} onPress={press}
      style={[s.button, secondary ? s.secondary : s.primary, disabled && s.disabled]}>
      <Text style={[s.buttonCopy, secondary ? s.buttonSecondaryCopy : s.buttonPrimaryCopy]}>{label}</Text>
      {Icon && <Icon size={16} color={color} />}
    </MotionPressable>
  );
}

function Pill({ text, tone = 'blue' }: { text: string; tone?: Tone }) {
  return <View style={[s.pill, { backgroundColor: tones[tone].fill }]}><Text style={[s.pillCopy, { color: tones[tone].color }]}>{text}</Text></View>;
}

function IconBox({ icon: Icon, tone = 'blue' }: { icon: LucideIcon; tone?: Tone }) {
  return <View style={[s.iconBox, { backgroundColor: tones[tone].fill }]}><Icon size={19} color={tones[tone].color} /></View>;
}

function RolePicker({ role, onChange }: { role: Role; onChange: (role: Role) => void }) {
  return (
    <View style={s.roles}>
      {(['student', 'parent'] as const).map(value => (
        <Pressable key={value} accessibilityRole="button" accessibilityState={{ selected: role === value }}
          onPress={() => onChange(value)} style={[s.roleButton, role === value && s.roleActive]}>
          <Text style={s.roleText}>{value === 'student' ? 'Школьник' : 'Родитель'}</Text>
        </Pressable>
      ))}
    </View>
  );
}

function Navigation({ route, onChange, compact = false }: { route: Route; onChange: (route: Route) => void; compact?: boolean }) {
  const position = Math.max(0, routes.findIndex(item => item.id === route)) * 20;
  const left = useAnimatedProgress(position, 260, position);
  return (
    <View accessibilityRole="tablist" accessibilityLabel="Разделы Уруя" style={compact ? s.mobileNav : s.nav}>
      {compact && <View pointerEvents="none" style={s.navIndicatorTrack}>
        <Animated.View style={[s.navIndicatorSlot, { left }]}>{route !== 'assistant' && <View style={s.navIndicator} />}</Animated.View>
      </View>}
      {routes.map(({ id, label, art }) => {
        const mainChat = compact && id === 'assistant';
        const size = mainChat ? 47 : compact ? 34 : 27;
        return <TourTarget key={id} name={`tab:${id}`} style={compact && s.navTarget}>
          <MotionPressable accessibilityRole="tab" accessibilityLabel={label} accessibilityState={{ selected: route === id }}
            onPress={() => onChange(id)} style={[s.navButton, compact && s.mobileNavButton, !compact && route === id && s.navSelected]}>
            {mainChat && <View pointerEvents="none" style={[s.chatBackdrop, route === id && s.chatBackdropActive]} />}
            {compact && route === id ? <ArrivingIllustration kind={art} size={size} /> : <Illustration kind={art} size={size} />}
            {!compact && <Text style={[s.navText, route === id && s.navTextSelected]}>{label}</Text>}
          </MotionPressable>
        </TourTarget>;
      })}
    </View>
  );
}

function Section({ title, children, action, compact, style, anchor }: {
  title: string; children: React.ReactNode; action?: React.ReactNode; compact: boolean; style?: StyleProp<ViewStyle>; anchor?: TourAnchor;
}) {
  return (
    <View style={[s.card, compact && s.cardCompact, style]}>
      <TourTarget name={anchor}><View style={s.cardHeader}><Text accessibilityRole="header" style={s.h2}>{title}</Text>{action}</View></TourTarget>
      {children}
    </View>
  );
}

function Link({ label, press }: { label: string; press: () => void }) {
  return <Pressable accessibilityRole="button" onPress={press} style={s.touchLink}><Text style={s.textLink}>{label}</Text></Pressable>;
}

function HomeworkList({ completions, onToggle, onHelp, compact, detailed = false, action }: {
  completions: string[]; onToggle?: (id: string) => void; onHelp?: (assignment: HomeworkAssignment) => void;
  compact: boolean; detailed?: boolean; action?: React.ReactNode;
}) {
  const homeList = compact && !detailed;
  return (
    <Section title={detailed ? 'Задания из дневника' : 'Домашние задания'} anchor={detailed ? 'homework-list' : undefined} compact={compact} action={action} style={homeList && s.homeTaskList}>
      {homework.map((entry, index) => {
        const done = completions.includes(entry.id);
        return (
          <View key={entry.id} style={[s.item, index === 0 && s.firstItem, homeList && s.homeTaskRow]}>
            <View style={[s.iconBox, { backgroundColor: tones[entry.color].fill }]}><Illustration kind={entry.id === 'reading' ? 'book' : 'notebook'} size={31} /></View>
            <View style={s.itemText}>
              <Text style={s.itemTitle}>{entry.title}</Text>
              <Text style={s.itemDetail}>{detailed ? entry.detail : entry.short}</Text>
            </View>
            {!compact && <Pill text={done ? 'Готово' : entry.due} tone={done ? 'done' : 'blue'} />}
            {(onHelp || onToggle) && <View style={s.homeworkActions}>
              {onHelp && (
                <MotionPressable accessibilityRole="button" accessibilityLabel={`Помощь с заданием по предмету «${entry.title}»`}
                  onPress={() => onHelp(entry)} style={s.homeworkHelp}>
                  <MessageCircleQuestionMark size={17} color={c.brandDark} />
                  <Text style={s.homeworkHelpText}>Помощь</Text>
                </MotionPressable>
              )}
              {onToggle && (
                <Pressable accessibilityRole="checkbox" accessibilityLabel={entry.title} accessibilityState={{ checked: done }}
                  onPress={() => onToggle(entry.id)} style={s.checkButton}>
                  <View style={[s.check, done && s.checked]}>{done && <Check size={17} color={c.surface} />}</View>
                </Pressable>
              )}
            </View>}
          </View>
        );
      })}
    </Section>
  );
}

function EventRows({ events, compact }: { events: SchoolEvent[]; compact: boolean }) {
  if (!events.length) return <Text style={s.empty}>На выбранные дни нет событий.</Text>;
  return events.map((event, index) => (
    <View key={event.id} style={[s.item, index === 0 && s.firstItem]}>
      <View style={s.dateTile}><Text style={s.time}>{event.allDay ? 'Весь день' : event.time}</Text></View>
      <View style={s.itemText}>
        <Text style={s.itemTitle}>{event.title}</Text>
        <Text style={s.itemDetail}>{compact ? (event.source === 'school' ? 'Школьный календарь' : 'Семейный календарь') : event.detail}</Text>
      </View>
      {!compact && <Pill text={event.source === 'school' ? 'Школа' : 'Семья'} tone={event.source === 'school' ? 'blue' : 'sand'} />}
    </View>
  ));
}

function Progress({ completed, total }: { completed: number; total: number }) {
  return (
    <View accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: total, now: completed }} style={s.progress}>
      <View style={[s.progressFill, { width: `${100 * completed / total}%` }]} />
    </View>
  );
}

function VacationGreeting({ compact, report, openPractice, calendar }: {
  compact: boolean; report: StudyReport | null; openPractice: () => void; calendar: AcademicCalendar;
}) {
  const today = yakutskDay();
  const active = calendar.vacations.find(period => period.confirmed && period.start <= today && today <= period.end);
  if (!active) return null;
  return (
    <Section title={active.quarter ? 'Молодец, четверть закончилась!' : 'Хороших каникул!'} compact={compact}>
      <Text style={s.empty}>{report
        ? `В последней тренировке ты справился с ${report.score} из ${report.quiz?.questions.length ?? questions.length} вопросов. Можешь вернуться к темам, которые хочется закрепить.`
        : 'Отдохни, а когда захочешь, проверь, что помнишь о дробях. Для знакомства с 6 классом можно попробовать делимость чисел.'}</Text>
      <Button label="К тренировке" press={openPractice} secondary />
    </Section>
  );
}

function ActDays() {
  const [act, setAct] = useState<ActStatus | null>(null);
  const [checking, setChecking] = useState(false);

  async function checkAct() {
    setChecking(true);
    try {
      const result = await getSchoolData<ActStatus>('/api/act-status', demoGrade);
      setAct(result ?? { status: 'unknown', message: 'Прогноз для проверки недоступен. Проверь официальное объявление школы.', source: actAnnouncement });
    } finally {
      setChecking(false);
    }
  }

  return (
    <Reveal delay={90} style={s.actCard}>
      <View style={s.cardHeader}>
        <View style={s.itemText}><Text accessibilityRole="header" style={s.h2}>Актированные дни</Text><Text style={s.itemDetail}>Якутск · {demoGrade} класс</Text></View>
        <ConditionArt code={71} size={43} />
      </View>
      <TourTarget name="weather-acts" style={s.inlineAnchor}>
        <Button label={checking ? 'Проверяем…' : `Проверить для ${demoGrade} класса`} press={() => void checkAct()} disabled={checking} secondary />
      </TourTarget>
      {act && <Text accessibilityLiveRegion="polite" style={s.itemDetail}>{act.message}</Text>}
      <View style={s.stats}>
        <Text accessibilityRole="link" onPress={() => void Linking.openURL(act?.source ?? actAnnouncement)} style={s.textLink}>Официальное объявление</Text>
        <Text accessibilityRole="link" onPress={() => void Linking.openURL(actRules)} style={s.textLink}>Правила и пороги</Text>
      </View>
    </Reveal>
  );
}

function Study({ compact, done, token }: { compact: boolean; done: (report: StudyReport) => void; token: string }) {
  const [open, setOpen] = useState(false);
  return (
    <Section title="Проверка знаний" compact={compact} action={<Illustration kind="notebook" size={47} />}>
      <Text style={s.empty}>Уруй подберёт три вопроса по пройденным темам. Если ошибёшься, можно попробовать похожий пример.</Text>
      {!token && <Text style={s.itemDetail}>В демопрофиле используются темы из демодневника 5 класса.</Text>}
      <TourTarget name="training" style={s.inlineAnchor}><Button label="Начать проверку" press={() => setOpen(true)} icon={ArrowRight} /></TourTarget>
      {open && <StudyQuiz token={token} close={() => setOpen(false)} done={done} />}
    </Section>
  );
}

function PracticeMetrics({ results }: { results: PracticeResult[] }) {
  const summary = practiceSummary(results);
  return (
    <>
      <Text style={s.itemTitle}>Самостоятельность в тренировке · {summary.independence}%</Text>
      <Progress completed={summary.independence} total={100} />
      <Text style={s.itemDetail}>Подсказок: {summary.help}. Повторных заданий: {summary.followUps}.</Text>
    </>
  );
}

function Family({ data, compact, wide, addTask, changeTask, goal }: {
  data: DemoState; compact: boolean; wide: boolean; addTask: (title: string) => void; changeTask: (id: string) => void; goal: React.ReactNode;
}) {
  const [newTask, setNewTask] = useState('');
  const parent = data.role === 'parent';
  const report = data.report;
  const reportQuestions = report?.quiz?.questions ?? questions;

  return (
    <>
      <PageHeading title="Семья" subtitle={parent ? 'Поручения и результаты Саши' : 'Что запланировали дома'} compact={compact}>
        <ArrivingIllustration kind="family" size={70} />
      </PageHeading>
      {goal}
      <View style={wide ? s.split : s.stacked}>
        <Section title="Задачи на сегодня" anchor="family-tasks" compact={compact} style={wide && s.left} action={<Illustration kind="notebook" size={41} />}>
          {parent && (
            <View style={s.form}>
              <TextInput accessibilityLabel="Новое поручение" value={newTask} onChangeText={setNewTask}
                placeholder="Например, собрать форму" placeholderTextColor={c.muted} maxLength={70}
                onSubmitEditing={() => { if (newTask.trim()) { addTask(newTask.trim()); setNewTask(''); } }} style={s.field} />
              <TourTarget name="family-assign" style={s.inlineAnchor}>
                <Button label="Назначить" icon={Plus} disabled={!newTask.trim()} press={() => { addTask(newTask.trim()); setNewTask(''); }} />
              </TourTarget>
            </View>
          )}
          {data.familyTasks.filter(task => !task.dueDay || task.dueDay === localDay() || task.status === 'open').map((task, index) => {
            const completed = task.status !== 'open';
            return (
              <View key={task.id} style={[s.item, !parent && index === 0 && s.firstItem]}>
                <IconBox icon={completed ? Check : Clock3} tone={completed ? 'done' : 'sand'} />
                <View style={s.itemText}><Text style={s.itemTitle}>{task.title}</Text><Text style={s.itemDetail}>{!completed && task.dueDay && task.dueDay < localDay() ? 'Осталось с прошлого дня' : task.detail}</Text></View>
                {!parent && !completed ? <Button label="Готово" press={() => changeTask(task.id)} secondary />
                  : <Pill text={completed ? 'Выполнено' : 'В работе'} tone={completed ? 'done' : 'blue'} />}
              </View>
            );
          })}
        </Section>
        {parent && (
          <Section title="Отчёт по учёбе" anchor="family-report" compact={compact} style={wide && s.right} action={<IconBox icon={GraduationCap} tone="done" />}>
            {report ? (
              <>
                <Text style={s.itemTitle}>{report.quiz ? `Проверка знаний · ${report.quiz.grade}-й класс` : 'Сложение дробей'}</Text>
                <Text style={s.rating}>{report.score}/{reportQuestions.length}</Text>
                {report.practice && <PracticeMetrics results={report.practice} />}
                <Text style={s.byline}>{new Date(report.completedAt).toLocaleString('ru-RU')}</Text>
                {reportQuestions.map((question, index) => {
                  const attempt = report.practice?.[index];
                  const repeatAnswer = attempt?.repeatAnswer;
                  const understood = attempt?.improved || report.answers[index] === question.correct;
                  const quizQuestion = report.quiz?.questions[index];
                  const feedback = quizQuestion
                    ? quizQuestion.errors?.[report.answers[index]] || quizQuestion.explanation
                    : practice[index].errors[report.answers[index]];
                  const retryChoice = (quizQuestion?.retry ?? practice[index].retry).choices[repeatAnswer ?? -1];
                  return (
                  <View key={question.prompt} style={[s.item, index === 0 && s.firstItem]}>
                    <View style={s.itemText}>
                      <Text style={s.itemTitle}>{question.prompt}</Text>
                      <Text style={s.itemDetail}>Ответ: {question.choices[report.answers[index]]}</Text>
                      {attempt?.followUps ? (
                        <Text style={s.itemDetail}>{feedback}</Text>
                      ) : null}
                      {repeatAnswer !== undefined && (
                        <Text style={s.itemDetail}>Ответ на похожее задание: {retryChoice}</Text>
                      )}
                    </View>
                    <Pill text={attempt?.improved ? 'Исправлено' : understood ? 'Верно' : 'Ошибка'} tone={understood ? 'done' : 'orange'} />
                  </View>
                  );
                })}
              </>
            ) : <Text style={s.empty}>Здесь появится результат, когда Саша закончит проверку по дробям.</Text>}
          </Section>
        )}
      </View>
    </>
  );
}

function Dashboard() {
  const { width } = useWindowDimensions();
  const desktop = width >= 820;
  const wide = width >= 1050;
  const compact = !desktop;
  const [route, setRoute] = useState<Route>('today');
  const [links, setLinks] = useState<Record<Role, string>>({ student: '', parent: '' });
  const [data, setData] = useState(initialDemo);
  const token = links[data.role];
  const { conversation, send, openHomeworkHelp } = useStudyChat(data, {
    onSolved: id => setData(current => current.taskCompletions.includes(id)
      ? current : { ...current, taskCompletions: [...current.taskCompletions, id] }),
    onCalendarChange: change => setData(current => applyCalendarAction(current, change)),
  });
  const [ready, setReady] = useState(false);
  const [hasEntered, setHasEntered] = useState(false);
  const [showWelcome, setShowWelcome] = useState(true);
  const active = ready && !showWelcome;
  const weather = useWeather(active);
  const { data: school, refresh: refreshSchool } = useRefreshableData(active, fetchSchoolCalendar, () => recommendedCalendar(demoGrade));
  const [refreshing, setRefreshing] = useState(false);
  const refreshInProgress = useRef(false);
  const refreshLinked = useRef<(() => Promise<void>) | null>(null);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const scrollOffset = useRef(0);
  const tourFrame = useRef<ComponentRef<typeof View>>(null);
  const [tourTargets] = useState(() => new Map<TourAnchor, ComponentRef<typeof View>>());
  const [frameSize, setFrameSize] = useState({ width: 0, height: 0 });
  const [seenTours, setSeenTours] = useState<Record<Role, boolean>>({ student: false, parent: false });
  const [tourIndex, setTourIndex] = useState<number | null>(null);
  const tourSteps = tours[data.role];

  useEffect(() => {
    let mounted = true;
    const started = Date.now();
    let timer: ReturnType<typeof setTimeout> | undefined;
    AsyncStorage.multiGet([storageKey, entryKey, tourKey('student'), tourKey('parent'), eventsKey]).then(([[, value], [, entered], [, student], [, parent], [, migrated]]) => {
      if (!mounted) return;
      setHasEntered(Boolean(entered));
      setShowWelcome(!entered);
      setSeenTours({ student: student === 'seen', parent: parent === 'seen' });
      if (value) {
        const restored = JSON.parse(value) as DemoState;
        const next = migrated === 'done' ? restored : withDemoWeek(restored);
        if (migrated !== 'done') void AsyncStorage.setItem(eventsKey, 'done').catch(() => undefined);
        setData(next.giftOffer?.author === 'student' ? { ...next, giftOffer: undefined } : next);
      }
    }).catch(() => undefined).finally(() => {
      if (mounted) timer = setTimeout(() => setReady(true), Math.max(0, 420 - (Date.now() - started)));
    });
    return () => { mounted = false; clearTimeout(timer); };
  }, []);
  useEffect(() => {
    if (ready) AsyncStorage.setItem(storageKey, JSON.stringify(data)).catch(() => undefined);
  }, [ready, data]);
  useEffect(() => {
    if (ready) showMiniApp();
  }, [ready]);

  useEffect(() => {
    if (ready && !showWelcome && !seenTours[data.role] && tourIndex === null) {
      setRoute('today');
      setTourIndex(0);
    }
  }, [ready, showWelcome, seenTours, data.role, tourIndex]);

  const refreshEnabled = active && tourIndex === null;
  const refreshData = () => {
    if (!refreshEnabled || refreshInProgress.current) return;
    refreshInProgress.current = true;
    setRefreshing(true);
    const work: Promise<unknown>[] = [refreshSchool(), new Promise(resolve => setTimeout(resolve, 520))];
    if (route === 'today' || route === 'weather') work.push(weather.refresh());
    if (route === 'calendar' && refreshLinked.current) work.push(refreshLinked.current());
    void Promise.allSettled(work).finally(() => {
      refreshInProgress.current = false;
      setRefreshing(false);
    });
  };

  const scrollTop = () => {
    scrollOffset.current = 0;
    scroll.current?.scrollTo({ y: 0, animated: false });
  };
  const go = (next: Route) => { setRoute(next); scrollTop(); };
  const showTourStep = (index: number) => {
    setTourIndex(index);
    go(tourSteps[index].route);
  };
  const finishTour = () => {
    const { role } = data;
    setSeenTours(current => ({ ...current, [role]: true }));
    void AsyncStorage.setItem(tourKey(role), 'seen').catch(() => undefined);
    setTourIndex(null);
    go('today');
  };
  const roleChange = (role: Role) => setData(current => ({ ...current, role }));
  const enter = (role: Role) => {
    roleChange(role);
    setHasEntered(true);
    setShowWelcome(false);
    go('today');
    void AsyncStorage.setItem(entryKey, 'demo').catch(() => undefined);
  };
  const toggle = (id: string) => setData(current => ({
    ...current,
    taskCompletions: current.taskCompletions.includes(id)
      ? current.taskCompletions.filter(task => task !== id)
      : [...current.taskCompletions, id],
  }));
  const addTask = (title: string) => setData(current => {
    const task: FamilyTask = { id: String(Date.now()), title, status: 'open', detail: 'Новое задание от родителя', dueDay: localDay() };
    return current.role === 'parent' ? { ...current, familyTasks: [task, ...current.familyTasks] } : current;
  });
  const changeTask = (id: string) => setData(current => ({
    ...current,
    familyTasks: current.familyTasks.map(task => {
      if (task.id !== id) return task;
      if (current.role === 'student' && task.status === 'open') return { ...task, status: 'submitted' };
      return task;
    }),
  }));
  const addEvent = (event: SchoolEvent) => setData(current => ({ ...current, events: [...current.events, event] }));
  const saveReport = (report: StudyReport) => setData(current => ({ ...current, report }));
  const addGift = (name: string) => setData(current => {
    if (current.role !== 'parent' || current.reward?.claimed || current.giftOffer) return current;
    const choices = current.giftDraft ?? [];
    const title = name.trim();
    if (!title || title.length > 60 || choices.length >= 6 ||
      choices.some(choice => choice.toLocaleLowerCase() === title.toLocaleLowerCase())) return current;
    return { ...current, giftDraft: [...choices, title] };
  });
  const removeGift = (title: string) => setData(current =>
    current.role === 'parent' && !current.giftOffer && !current.reward?.claimed
      ? { ...current, giftDraft: (current.giftDraft ?? []).filter(choice => choice !== title) } : current);
  const offerGifts = () => setData(current => {
    if (current.role !== 'parent' || current.reward?.claimed || current.giftOffer) return current;
    const choices = current.giftDraft ?? [];
    if (choices.length < 2) return current;
    return { ...current, giftDraft: undefined, giftOffer: { id: String(Date.now()), author: 'parent', choices } };
  });
  const chooseGift = (id: string, position: number) => setData(current => {
    const offer = current.giftOffer;
    if (current.role !== 'student' || !offer || offer.id !== id || offer.author !== 'parent'
      || current.reward?.claimed) return current;
    const title = offer.choices[position];
    return title ? { ...current, giftOffer: undefined, reward: { title, claimed: false } } : current;
  });
  const closeGiftOffer = (id: string) => setData(current => current.role === 'parent' && current.giftOffer?.id === id
    ? { ...current, giftOffer: undefined } : current);
  const claimPrize = () => setData(current => {
    const reward = current.reward;
    if (current.role !== 'parent' || current.giftOffer || !reward || reward.claimed) return current;
    return getGoals(current).every(goal => goal.complete)
      ? { ...current, reward: { ...reward, claimed: true } } : current;
  });

  const activeRoute = route === 'weather' ? 'today' : route;
  const schoolToday = localDay();
  const todaysEvents = data.events.filter(item => item.date === schoolToday).sort((a, b) => a.time.localeCompare(b.time));
  const newTask = data.role === 'student' && data.familyTasks.find(task => task.status === 'open' && task.dueDay === schoolToday);

  if (!ready) return <SafeAreaView style={s.screen}><StatusBar barStyle="dark-content" /><UruiLoader /></SafeAreaView>;
  if (showWelcome) return (
    <SafeAreaView style={s.screen}><StatusBar barStyle="dark-content" />
      <WelcomeScreen compact={compact} enter={enter} cancel={hasEntered ? () => setShowWelcome(false) : undefined} />
    </SafeAreaView>
  );

  return (
    <SafeAreaView style={s.screen}>
      <StatusBar barStyle="dark-content" />
      <TourTargets.Provider value={tourTargets}>
      <View ref={tourFrame} collapsable={false} style={s.frame} onLayout={({ nativeEvent: { layout } }) => {
        setFrameSize(current => current.width === layout.width && current.height === layout.height ? current : { width: layout.width, height: layout.height });
      }}>
      <View style={s.shell} pointerEvents={tourIndex === null ? 'auto' : 'none'} accessibilityElementsHidden={tourIndex !== null}
        importantForAccessibility={tourIndex === null ? 'auto' : 'no-hide-descendants'} aria-hidden={tourIndex !== null}>
        {desktop && (
          <View style={s.sidebar}>
            <View><BrandLogo height={42} /><Navigation route={activeRoute} onChange={go} /></View>
            <View>
              <View style={s.profile}>
                <View style={s.avatar}><GraduationCap size={19} color={c.brandDark} /></View>
                <View><Text style={s.profileTitle}>Саша Иванов</Text><Text style={s.profileSub}>5 класс · Демо-профиль</Text></View>
              </View>
            </View>
          </View>
        )}
        <View style={s.body}>
          {(desktop || (route !== 'today' && route !== 'assistant' && route !== 'weather')) && <View style={[s.topbar, compact && s.topbarCompact]}>
            {desktop ? <Text style={s.topbarTitle}>{route === 'weather' ? 'Погода' : routes.find(item => item.id === route)?.label}</Text> : <BrandLogo />}
            <View style={s.statusRow}>
              {desktop && <View style={s.statusRow}><View style={s.statusDot} /><Text style={s.status}>Демонстрационные данные</Text></View>}
              {route !== 'today' && route !== 'weather' && route !== 'assistant' && <RefreshButton onPress={refreshData} />}
              <MotionPressable accessibilityRole="button" accessibilityLabel="Профиль" onPress={() => go('family')}
                style={s.entryButton}><Illustration kind="family" size={28} /></MotionPressable>
            </View>
          </View>}
          {route === 'assistant' ? (
            <Assistant key={data.role} compact={compact} conversation={conversation} send={send} go={go}
              refreshing={refreshing} refreshEnabled={refreshEnabled} onRefresh={refreshData} />
          ) : (
          <RefreshScrollView scrollRef={scroll} refreshing={refreshing} refreshEnabled={refreshEnabled} onRefresh={refreshData}
            testID="app-scroll" style={s.scroll} keyboardShouldPersistTaps="handled" scrollEventThrottle={32}
            onScroll={({ nativeEvent }) => { scrollOffset.current = nativeEvent.contentOffset.y; }}>
            <View key={route} style={[s.page, compact && s.pageCompact]}>
              {route === 'today' && <HomeScreen data={data} wide={wide} weather={weather} onRefresh={refreshData}
                openWeather={() => go('weather')} openChat={() => go('assistant')} openGoal={() => go('family')}
                openAssignments={() => go('homework')} openCalendar={() => go('calendar')} openProfile={() => go('family')}
                notice={<>
                  {newTask && <Section title="Новое поручение от родителя" compact={compact}
                    action={<Link label="К поручениям" press={() => go('family')} />}><Text style={s.empty}>{newTask.title}</Text></Section>}
                  <VacationGreeting compact={compact} report={data.report} calendar={school} openPractice={() => go('homework')} />
                </>}
                tasks={<HomeworkList compact={compact} completions={data.taskCompletions} onToggle={data.role === 'student' ? toggle : undefined}
                    action={<Link label="Все задания" press={() => go('homework')} />} />}
                calendar={<Section title="В календаре" compact={compact} action={<Link label="Календарь" press={() => go('calendar')} />}>
                  <EventRows events={todaysEvents.slice(0, 2)} compact={compact} />
                </Section>} />}
              {route === 'weather' && <WeatherScreen state={weather} back={() => go('today')} schoolWeather={<ActDays />} onRefresh={refreshData} />}
              {route === 'calendar' && <CalendarScreen key={data.role} data={data} save={addEvent} compact={compact} school={school} scrollTop={scrollTop} token={token}
                setToken={value => setLinks(current => ({ ...current, [data.role]: value }))}
                refreshLinked={refreshLinked} onRefresh={refreshData} />}
              {route === 'homework' && (
                <>
                  <PageHeading title="Задания" subtitle="Тренировки и задания для 5 класса" compact={compact}>
                    <ArrivingIllustration kind="backpack" size={70} />
                  </PageHeading>
                  <View style={wide ? s.split : s.stacked}>
                    <Reveal delay={50} style={wide && s.left}>
                      {data.role === 'student' ? <Study compact={compact} done={saveReport} token={token} />
                        : <Section title="Мини-проверка" compact={compact}><Text style={s.empty}>Отчёт доступен родителю после проверки.</Text>
                          <Button label="Открыть отчёт" press={() => go('family')} icon={ChevronRight} /></Section>}
                    </Reveal>
                    <Reveal delay={90} style={wide && s.right}>
                      <HomeworkList compact={compact} completions={data.taskCompletions} detailed
                        onToggle={data.role === 'student' ? toggle : undefined}
                        onHelp={data.role === 'student' ? assignment => { openHomeworkHelp(assignment); go('assistant'); } : undefined} />
                    </Reveal>
                  </View>
                </>
              )}
              {route === 'family' && <Reveal style={s.stacked}>
                <Family data={data} compact={compact} wide={wide} addTask={addTask} changeTask={changeTask}
                  goal={<GoalDetails key={data.role} data={data} addGift={addGift} removeGift={removeGift}
                    offerGifts={offerGifts} chooseGift={chooseGift}
                    closeGiftOffer={closeGiftOffer} claim={claimPrize} practice={() => go('homework')} />} />
                <Section title="Демо-профиль" compact={compact} action={<Illustration kind="family" size={41} />}>
                  <RolePicker role={data.role} onChange={roleChange} />
                  <TourTarget name="profile" style={s.inlineAnchor}><Button label="Показать обзор" press={() => showTourStep(0)} secondary /></TourTarget>
                  <Button label="Открыть экран входа" press={() => setShowWelcome(true)} secondary icon={LogIn} />
                </Section>
              </Reveal>}
            </View>
          </RefreshScrollView>
          )}
          {compact && <Navigation route={activeRoute} onChange={go} compact />}
        </View>
      </View>
      {refreshing && <UruiLoader refreshing />}
      {tourIndex !== null && frameSize.width > 0 && frameSize.height > 0 && (
        <TourOverlay steps={tourSteps} index={tourIndex} frame={tourFrame} size={frameSize} scroll={scroll} scrollOffset={scrollOffset}
          back={() => showTourStep(tourIndex - 1)} close={finishTour}
          next={() => tourIndex === tourSteps.length - 1 ? finishTour() : showTourStep(tourIndex + 1)} />
      )}
      </View>
      </TourTargets.Provider>
    </SafeAreaView>
  );
}

export default function App() {
  return <SafeAreaProvider><Typography><Dashboard /></Typography></SafeAreaProvider>;
}
