import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight } from 'lucide-react-native';
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import type { ComponentRef, ReactNode, RefObject } from 'react';
import { Platform, ScrollView, StyleSheet, View } from 'react-native';
import type { StyleProp, ViewStyle } from 'react-native';
import type { Role, Route } from './demo';
import { MotionPressable, Reveal } from './motion';
import { Text } from './Typography';
import { palette as c } from './theme';

export type TourAnchor =
  | 'home-goal' | 'calendar-dates' | 'calendar-add' | 'chat-input' | 'training' | 'homework-list'
  | 'family-assign' | 'family-tasks' | 'family-report' | 'family-prize'
  | 'weather-forecast' | 'weather-acts' | 'profile'
  | `tab:${Route}`;

type TourStep = { route: Route; target: TourAnchor; title: string; description: string };
const chatTab: TourStep = { route: 'today', target: 'tab:assistant', title: 'Уруй всегда под рукой',
  description: 'Кнопка с пузырями открывает чат. Здесь можно задать вопрос по урокам, расписанию и поручениям.' };
const calendar: TourStep = { route: 'calendar', target: 'calendar-dates', title: 'Посмотрите день',
  description: 'Нажмите на дату, чтобы увидеть уроки и семейные дела. Праздники и каникулы отмечены в сетке месяца.' };
const parentOnly: TourStep = { route: 'calendar', target: 'calendar-add', title: 'Добавьте семейный план',
  description: 'Нажмите плюс, чтобы добавить событие на выбранный день. Например, тренировку, визит или выходной.' };
const weather: TourStep = { route: 'weather', target: 'weather-forecast', title: 'Прогноз и одежда',
  description: 'Переключайте дни для прогноза в Якутске. Ниже Уруй подскажет, что надеть с учётом холода, ветра и осадков.' };
const acts: TourStep = { route: 'weather', target: 'weather-acts', title: 'Проверьте актировку',
  description: 'Откройте проверку для 5 класса. Рядом есть ссылка на официальное объявление школы или управления образования.' };
const profile: TourStep = { route: 'family', target: 'profile', title: 'Подсказки можно повторить',
  description: 'В демо-профиле можно переключить роль, вернуться к экрану входа и снова открыть этот обзор.' };

export const tours: Record<Role, readonly TourStep[]> = {
  parent: [
    { route: 'today', target: 'tab:today', title: 'Ваши возможности в Уруе',
      description: 'На главной видно, как идёт учёба и что запланировано. Покажем, где поручить дело, увидеть результат и настроить приз.' },
    { route: 'family', target: 'family-assign', title: 'Поручите дело ребёнку',
      description: 'Напишите поручение и нажмите «Назначить». Когда ребёнок отметит выполнение, оно появится здесь со статусом «Выполнено».' },
    { route: 'family', target: 'family-report', title: 'Посмотрите, как ребёнок справился',
      description: 'В отчёте видны ответы, ошибки, повторные попытки и доля самостоятельной работы после тренировки.' },
    { route: 'family', target: 'family-prize', title: 'Договоритесь о призе',
      description: 'Предложите несколько подарков, а ребёнок выберет один. Когда все шаги пройдены, здесь можно отметить вручение.' },
    calendar, parentOnly, chatTab,
    { route: 'assistant', target: 'chat-input', title: 'Спросите про учёбу',
      description: 'Введите вопрос. Уруй может подсказать, что задано, показать план и объяснить учебную тему.' },
    { route: 'homework', target: 'homework-list', title: 'Откройте задания из дневника',
      description: 'Здесь собраны задания и отметки о выполнении. Результат учебной тренировки появляется в разделе «Семья».' },
    weather, acts, profile,
  ],
  student: [
    { route: 'today', target: 'tab:today', title: 'Твой день в Уруе',
      description: 'На главной видны домашка, ближайшие события и погода. Покажем, где искать помощь и как двигаться к призу.' },
    { route: 'today', target: 'home-goal', title: 'Посмотри, сколько осталось до приза',
      description: 'Выполняй задания и пройди проверку по дробям. Карточка показывает, сколько шагов уже сделано.' },
    { ...calendar, title: 'Выбери день в календаре', description: 'Нажми на дату, чтобы посмотреть уроки, кружки и семейные дела. Здесь отмечены выходные и каникулы.' },
    { ...chatTab, description: 'Кнопка с пузырями открывает Уруя. Напиши, если хочешь разобраться с уроком или узнать свой план.' },
    { route: 'assistant', target: 'chat-input', title: 'Задай вопрос',
      description: 'Напиши свой вопрос или выбери готовую подсказку. Уруй поможет разобрать тему шаг за шагом.' },
    { route: 'homework', target: 'training', title: 'Потренируйся на примерах',
      description: 'Начни проверку по дробям. Можно взять подсказку, а после ошибки Уруй даст похожее задание.' },
    { route: 'homework', target: 'homework-list', title: 'Отмечай сделанную домашку',
      description: 'Отметь задание, когда закончишь. Прогресс на главной обновится.' },
    { route: 'family', target: 'family-tasks', title: 'Найди поручения от родителей',
      description: 'Здесь видно, что попросили сделать дома. Нажми «Готово», чтобы отправить поручение на проверку.' },
    { ...weather, title: 'Узнай, что надеть', description: 'Посмотри прогноз для Якутска и совет по одежде. Можно выбрать любой из семи дней.' },
    { ...acts, title: 'Проверь актировку', description: 'Здесь можно проверить, действует ли актировка для твоего класса, и открыть официальное объявление.' },
    { ...profile, description: 'Если захочешь ещё раз посмотреть подсказки, нажми «Показать обзор» в демо-профиле.' },
  ],
};

type ViewRef = ComponentRef<typeof View>;
type ScrollRef = ComponentRef<typeof ScrollView>;
type Bounds = { x: number; y: number; width: number; height: number };
export const TourTargets = createContext<Map<TourAnchor, ViewRef> | null>(null);

export function TourTarget({ name, children, style }: { name?: TourAnchor; children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const targets = useContext(TourTargets);
  const previous = useRef<ViewRef | null>(null);
  const attach = useCallback((node: ViewRef | null) => {
    if (targets && name) {
      if (node) targets.set(name, node);
      else if (targets.get(name) === previous.current) targets.delete(name);
    }
    previous.current = node;
  }, [targets, name]);
  return name ? <View ref={attach} collapsable={false} testID={'tour-anchor-' + name} style={style}>{children}</View> : <>{children}</>;
}

type Measurable = Pick<ViewRef, 'measureInWindow'>;

function bounds(node: Measurable | null | undefined): Promise<Bounds | null> {
  if (!node) return Promise.resolve(null);
  return new Promise(resolve => {
    const timer = setTimeout(() => resolve(null), 100);
    node.measureInWindow((x, y, width, height) => {
      clearTimeout(timer);
      resolve(width > 0 && height > 0 && Number.isFinite(x + y) ? { x, y, width, height } : null);
    });
  });
}

function sameBox(a: Bounds | null, b: Bounds) {
  return a && a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height;
}

const inset = 14;
const gap = 29;
const focusPadding = 4;
const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), Math.max(low, high));

export function TourOverlay({ steps, index, frame, size, scroll, scrollOffset, back, next, close }: {
  steps: readonly TourStep[]; index: number; frame: RefObject<ViewRef | null>; size: { width: number; height: number };
  scroll: RefObject<ScrollRef | null>; scrollOffset: RefObject<number>; back: () => void; next: () => void; close: () => void;
}) {
  const targets = useContext(TourTargets);
  const panel = useRef<ViewRef>(null);
  const dismiss = useRef(close);
  dismiss.current = close;
  const [focus, setFocus] = useState<{ index: number; box: Bounds } | null>(null);
  const [panelHeight, setPanelHeight] = useState(198);
  const step = steps[index];
  const { width, height } = size;
  const box = focus?.index === index ? focus.box : null;
  const fixedTarget = step.target.startsWith('tab:') || step.target === 'chat-input';

  useEffect(() => {
    let mounted = true;
    let measuring = false;
    let previousScroll = -1;

    async function measure() {
      if (measuring) return;
      measuring = true;
      try {
        const [anchor, origin, viewport] = await Promise.all([
          bounds(targets?.get(step.target)), bounds(frame.current), bounds(fixedTarget ? null : scroll.current),
        ]);
        if (!mounted || !anchor || !origin) return;
        if (viewport) {
          const limit = viewport.y + viewport.height - focusPadding;
          const before = anchor.y < viewport.y + focusPadding;
          if (before || anchor.y + anchor.height > limit) {
            const goal = Math.max(0, Math.round(scrollOffset.current + anchor.y - viewport.y - Math.min(110, viewport.height * 0.2)));
            if (goal !== previousScroll && Math.abs(goal - scrollOffset.current) > 3) {
              previousScroll = goal;
              scroll.current?.scrollTo({ y: goal, animated: false });
              return;
            }
          }
        }
        const x = clamp(Math.round(anchor.x - origin.x - focusPadding), 0, width);
        const y = clamp(Math.round(anchor.y - origin.y - focusPadding), 0, height);
        const right = clamp(Math.round(anchor.x + anchor.width - origin.x + focusPadding), x, width);
        const bottom = clamp(Math.round(anchor.y + anchor.height - origin.y + focusPadding), y, height);
        const measured = { x, y, width: right - x, height: bottom - y };
        if (measured.height < 8 || measured.width < 8) return;
        setFocus(current => current?.index === index && sameBox(current.box, measured) ? current : { index, box: measured });
      } finally {
        measuring = false;
      }
    }

    void measure();
    const poll = setInterval(() => void measure(), 125);
    return () => { mounted = false; clearInterval(poll); };
  }, [fixedTarget, frame, height, index, scroll, scrollOffset, step.target, targets, width]);

  useEffect(() => {
    if (Platform.OS !== 'web') return;
    const node = panel.current as unknown as HTMLElement | null;
    const controls = () => node ? [...node.querySelectorAll<HTMLElement>('[role="button"]:not([aria-disabled="true"])')] : [];
    const frameId = requestAnimationFrame(() => controls().at(-1)?.focus({ preventScroll: true }));

    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') { event.preventDefault(); dismiss.current(); }
      if (event.key !== 'Tab') return;
      const buttons = controls();
      const first = buttons[0];
      const last = buttons.at(-1);
      if (!first || !last) return;
      if (!node?.contains(document.activeElement) || (event.shiftKey ? document.activeElement === first : document.activeElement === last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus({ preventScroll: true });
      }
    }

    document.addEventListener('keydown', onKey);
    return () => { cancelAnimationFrame(frameId); document.removeEventListener('keydown', onKey); };
  }, [index]);

  const cardWidth = Math.min(365, width - inset * 2);
  const anchorCenter = box ? box.x + box.width / 2 : width / 2;
  const left = clamp(anchorCenter - cardWidth / 2, inset, width - inset - cardWidth);
  const above = box ? box.y >= panelHeight + gap + inset || (height - (box.y + box.height) < panelHeight + gap + inset && box.y > height - (box.y + box.height)) : false;
  const idealTop = box ? above ? box.y - panelHeight - gap : box.y + box.height + gap : (height - panelHeight) / 2;
  const top = clamp(idealTop, inset, height - panelHeight - inset);
  const arrowY = above ? top + panelHeight : top - 27;
  const arrowFits = box && (above ? arrowY + 25 <= box.y + 2 : arrowY >= box.y + box.height - 2);
  const final = index === steps.length - 1;

  return (
    <View style={StyleSheet.absoluteFill} role="dialog" aria-modal accessibilityViewIsModal accessibilityLabel="Обзор возможностей"
      onAccessibilityEscape={close} testID="feature-tour">
      {box ? <>
        <View style={[t.shade, { left: 0, right: 0, top: 0, height: box.y }]} />
        <View style={[t.shade, { left: 0, top: box.y, width: box.x, height: box.height }]} />
        <View style={[t.shade, { left: box.x + box.width, right: 0, top: box.y, height: box.height }]} />
        <View style={[t.shade, { left: 0, right: 0, top: box.y + box.height, bottom: 0 }]} />
        <View testID="tour-spotlight" pointerEvents="none" style={[t.outline, { left: box.x, top: box.y, width: box.width, height: box.height }]} />
      </> : <View style={[StyleSheet.absoluteFill, t.shade]} />}
      {arrowFits && <View testID="tour-arrow" pointerEvents="none" style={[t.arrow, { top: arrowY, left: clamp(anchorCenter - 13, inset, width - inset - 26) }]}>
        {above ? <ArrowDown size={19} strokeWidth={2.8} color="#E5F3FF" /> : <ArrowUp size={19} strokeWidth={2.8} color="#E5F3FF" />}
      </View>}
      <View ref={panel} collapsable={false} style={[t.position, { left, top, width: cardWidth }]} onLayout={event => setPanelHeight(event.nativeEvent.layout.height)}>
        <Reveal key={index} style={t.card}>
          <ScrollView style={{ maxHeight: Math.max(148, height - inset * 2 - 28) }} contentContainerStyle={t.cardContent}
            keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}>
            <View style={t.topRow}>
              <Text style={t.counter}>Шаг {index + 1} из {steps.length}</Text>
              <MotionPressable accessibilityRole="button" onPress={close} style={t.skip}><Text style={t.link}>Пропустить</Text></MotionPressable>
            </View>
            <Text accessibilityRole="header" accessibilityLiveRegion="polite" style={t.title}>{step.title}</Text>
            <Text style={t.description}>{step.description}</Text>
            <View style={t.controls}>
              {index > 0 && <MotionPressable accessibilityRole="button" onPress={back} style={t.back}>
                <ChevronLeft size={17} color={c.brandDark} /><Text style={t.link}>Назад</Text>
              </MotionPressable>}
              <MotionPressable accessibilityRole="button" onPress={next} style={t.next}>
                <Text style={t.nextText}>{final ? 'Готово' : 'Далее'}</Text>
                {!final && <ChevronRight size={17} color="#FFFFFF" />}
              </MotionPressable>
            </View>
          </ScrollView>
        </Reveal>
      </View>
    </View>
  );
}

const t = StyleSheet.create({
  shade: { position: 'absolute', backgroundColor: 'rgba(11, 29, 62, 0.64)' },
  outline: { position: 'absolute', borderWidth: 2, borderColor: '#B9DBFF', borderRadius: 17, boxShadow: '0 0 16px rgba(113, 180, 255, 0.58)' },
  position: { position: 'absolute' },
  arrow: { position: 'absolute', alignItems: 'center', justifyContent: 'center', width: 26, height: 26 },
  card: { borderRadius: 21, backgroundColor: '#FFFFFF', borderWidth: 1, borderColor: '#D5E6FD', boxShadow: '0 13px 32px rgba(11, 28, 60, 0.28)' },
  cardContent: { padding: 15, gap: 7 },
  topRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  counter: { color: c.brandDark, backgroundColor: c.blueLight, borderRadius: 9, paddingVertical: 5, paddingHorizontal: 8, fontSize: 11, fontWeight: '800' },
  skip: { minHeight: 44, paddingHorizontal: 6, justifyContent: 'center' },
  title: { color: c.ink, fontSize: 21, lineHeight: 27, fontWeight: '800' },
  description: { color: c.secondary, fontSize: 14, lineHeight: 20 },
  controls: { flexDirection: 'row', justifyContent: 'flex-end', gap: 8, marginTop: 4 },
  back: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', minHeight: 44, paddingHorizontal: 8 },
  next: { flexDirection: 'row', gap: 5, alignItems: 'center', justifyContent: 'center', minHeight: 44, paddingHorizontal: 14, backgroundColor: c.action, borderRadius: 13 },
  link: { color: c.brandDark, fontSize: 13, fontWeight: '800' },
  nextText: { color: '#FFFFFF', fontSize: 14, fontWeight: '800' },
});
