import { Check, ChevronLeft, ChevronRight, Plus } from 'lucide-react-native';
import { useEffect, useRef, useState } from 'react';
import type { ComponentRef, RefObject } from 'react';
import { Image, Linking, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { Text, TextInput } from './Typography';
import { localDay } from './demo';
import type { DemoState, SchoolEvent } from './demo';
import { Action, foxWelcome } from './Experience';
import { ArrivingIllustration, Illustration } from './Illustration';
import { MotionPressable, Reveal } from './motion';
import { schoolDateRange } from './schoolCalendar';
import type { AcademicCalendar } from './schoolCalendar';
import { palette as c, styles as s } from './theme';
import { TourTarget } from './Tour';
import { activities, activityIcon } from './activityIcons';
import { ActivityMark } from './ActivityMark';
import { PageHeading } from './PageHeading';
import { calendarRequest } from './linkedCalendar';

type CalendarRow = SchoolEvent & { link?: string; sourceLabel?: string };

const monthHeight = 350;
const pastMonths = 12;
const monthOffsets = Array.from({ length: 31 }, (_, index) => index - pastMonths);
const weekdays = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];
const monthName = new Intl.DateTimeFormat('ru-RU', { month: 'long', year: 'numeric' });
const longDay = new Intl.DateTimeFormat('ru-RU', { weekday: 'long', day: 'numeric', month: 'long' });
const read = (value: string) => new Date(value + 'T12:00:00');
const iso = (date: Date) => [date.getFullYear(), String(date.getMonth() + 1).padStart(2, '0'), String(date.getDate()).padStart(2, '0')].join('-');
const move = (date: Date, days: number) => new Date(date.getFullYear(), date.getMonth(), date.getDate() + days, 12);
const weekday = (date: Date) => (date.getDay() + 6) % 7;
const capital = (value: string) => value.charAt(0).toUpperCase() + value.slice(1);

export function CalendarScreen({ data, compact, save, school, scrollTop, token, setToken, refreshLinked, onRefresh }: {
  data: DemoState; compact: boolean; save: (event: SchoolEvent) => void; school: AcademicCalendar; scrollTop: () => void;
  token: string; setToken: (token: string) => void;
  refreshLinked: RefObject<(() => Promise<void>) | null>; onRefresh: () => void;
}) {
  const parent = data.role === 'parent';
  const today = localDay();
  const origin = read(today);
  const [selected, setSelected] = useState(today);
  const [monthIndex, setMonthIndex] = useState(pastMonths);
  const [dayView, setDayView] = useState(false);
  const showMonths = !compact || !dayView;
  const [week, setWeek] = useState(() => iso(move(origin, -weekday(origin))));
  const [source, setSource] = useState<'all' | 'school' | 'family'>('all');
  const [showForm, setShowForm] = useState(false);
  const [title, setTitle] = useState('');
  const [time, setTime] = useState('');
  const [icon, setIcon] = useState<string>();
  const [linkOpen, setLinkOpen] = useState(false);
  const [draftCode, setDraftCode] = useState('');
  const loadedToken = useRef('');
  const [linkedEvents, setLinkedEvents] = useState<SchoolEvent[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const writeKey = useRef('');
  const linkedRequest = useRef(false);
  const events = token ? linkedEvents : data.events;
  async function connect() {
    if (linkedRequest.current) return;
    const code = token || draftCode.trim();
    linkedRequest.current = true;
    setBusy(true);
    setError('');
    try {
      setLinkedEvents(await calendarRequest(code));
      loadedToken.current = code;
      setToken(code);
      setDraftCode('');
      setLinkOpen(false);
    } catch (err) { setError(err instanceof Error ? err.message : 'Ошибка связи'); }
    finally { linkedRequest.current = false; setBusy(false); }
  }

  useEffect(() => {
    if (!token) return;
    let mounted = true;
    refreshLinked.current = async () => {
      if (linkedRequest.current) return;
      linkedRequest.current = true;
      setBusy(true);
      setError('');
      try {
        const events = await calendarRequest(token);
        if (mounted) { setLinkedEvents(events); loadedToken.current = token; }
      } catch (err) {
        if (mounted) setError(err instanceof Error ? err.message : 'Ошибка связи');
      } finally {
        linkedRequest.current = false;
        if (mounted) setBusy(false);
      }
    };
    if (loadedToken.current !== token) void refreshLinked.current();
    return () => { mounted = false; refreshLinked.current = null; };
  }, [refreshLinked, token]);

  const [calendar, setCalendar] = useState<'school' | 'family'>('family');
  const [dayOff, setDayOff] = useState(false);
  const months = useRef<ComponentRef<typeof ScrollView>>(null);
  const monthPositioned = useRef(false);
  const days = useRef<ComponentRef<typeof ScrollView>>(null);
  const weekDays = Array.from({ length: 14 }, (_, index) => move(read(week), index));
  const periods = [...school.holidays.map(period => ({ ...period, type: 'holiday' as const })),
    ...school.vacations.map(period => ({ ...period, type: 'vacation' as const }))];
  const periodOn = (day: string) => periods.filter(period => period.start <= day && day <= period.end);
  const familyOn = (day: string) => token ? [] : data.familyTasks.filter(task => (task.dueDay ?? today) === day);
  const rows: CalendarRow[] = [
    ...events.filter(event => event.date === selected),
    ...periodOn(selected).map(period => ({ id: period.title + period.start, date: selected, title: period.title,
      detail: schoolDateRange(period), link: period.source, sourceLabel: period.sourceLabel,
      time: '', allDay: true, source: 'school' as const })),
    ...familyOn(selected).map(task => ({
      id: 'task-' + task.id, title: task.title, date: selected,
      detail: task.status === 'open' ? task.detail : 'Поручение выполнено',
      time: task.detail.match(/(\d\d:\d\d)/)?.[1] ?? '', source: 'family' as const,
    })),
  ].filter(event => source === 'all' || event.source === source).sort((a, b) => a.time.localeCompare(b.time));
  const canSave = Boolean(title.trim()) && (dayOff || /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(time.trim()));
  const monthFor = (offset: number) => new Date(origin.getFullYear(), origin.getMonth() + offset, 1, 12);

  useEffect(() => { days.current?.scrollTo({ x: 0, animated: false }); }, [week]);
  useEffect(() => { if (!showMonths) monthPositioned.current = false; }, [showMonths]);

  function scrollMonth(index: number) {
    const target = Math.max(0, Math.min(monthOffsets.length - 1, index));
    setMonthIndex(target);
    months.current?.scrollTo({ y: target * monthHeight, animated: Math.abs(monthIndex - target) <= 1 });
  }

  function choose(day: Date, fromMonth = false) {
    setSelected(iso(day));
    if (fromMonth || iso(day) < week || iso(day) > iso(weekDays[13])) {
      setWeek(iso(move(day, -weekday(day))));
    }
    const index = pastMonths + (day.getFullYear() - origin.getFullYear()) * 12 + day.getMonth() - origin.getMonth();
    if (fromMonth) setMonthIndex(Math.max(0, Math.min(monthOffsets.length - 1, index)));
    else scrollMonth(index);
  }

  function openDay(day: Date, fromMonth = false) {
    choose(day, fromMonth);
    setDayView(true);
    if (compact) scrollTop();
  }

  function shiftWeek(amount: number) {
    const next = move(read(week), amount);
    setWeek(iso(next));
    choose(next);
  }

  async function addEvent() {
    if (!canSave || linkedRequest.current) return;
    writeKey.current ||= Date.now().toString(36) + '-' + Math.random().toString(36).slice(2);
    const event = { id: writeKey.current, title: title.trim(), time: dayOff ? '' : time.trim(), allDay: dayOff, source: calendar, date: selected, detail: 'Добавлено в приложении', icon: activityIcon(title, icon) };
    if (token) {
      linkedRequest.current = true;
      setBusy(true);
      setError('');
      try { setLinkedEvents(await calendarRequest(token, event)); }
      catch (err) { setError(err instanceof Error ? err.message : 'Ошибка сохранения'); return; }
      finally { linkedRequest.current = false; setBusy(false); }
    } else save(event);
    writeKey.current = '';
    setIcon(undefined);
    setSource('all');
    setTitle('');
    setTime('');
    setDayOff(false);
    setShowForm(false);
  }

  return (
    <>
      <PageHeading title="Календарь" subtitle="Уроки, кружки и семейные планы" compact={compact}>
        {showMonths && <ArrivingIllustration kind="calendar" size={parent ? 50 : 70} />}
        {compact && dayView && <Pressable accessibilityRole="button" accessibilityLabel="Показать месяцы"
          style={k.iconButton} onPress={() => setDayView(false)}><Illustration kind="calendar" size={29} /></Pressable>}
        {<TourTarget name="calendar-add"><MotionPressable accessibilityRole="button" accessibilityState={{ expanded: showForm }} accessibilityLabel={showForm ? 'Закрыть форму' : 'Добавить событие'}
          style={[k.iconButton, showForm && k.choiceActive]} onPress={() => setShowForm(value => !value)}>
          <Plus size={23} color={c.brandDark} style={showForm ? { transform: [{ rotate: '45deg' }] } : undefined} />
        </MotionPressable></TourTarget>}
      </PageHeading>
      <View style={s.stats}>
        <Action label={token ? 'Обновить из Telegram' : 'Связать с Telegram'} kind="quiet"
          disabled={busy} onPress={token ? onRefresh : () => setLinkOpen(!linkOpen)} />
        {!!token && <Action label="Отключить" kind="quiet" disabled={busy} onPress={() => { loadedToken.current = ''; setToken(''); setLinkedEvents([]); setError(''); }} />}
      </View>
      {linkOpen && <View style={s.card}>
        <Text style={s.itemDetail}>В личном чате Уруя отправьте /link_calendar и вставьте код.</Text>
        <TextInput accessibilityLabel="Код календаря" secureTextEntry value={draftCode} onChangeText={setDraftCode} style={s.field} autoCapitalize="none" />
        <Action label="Подключить календарь" onPress={() => void connect()} disabled={busy || !draftCode.trim()} />
      </View>}
      {!!error && <Text accessibilityRole="alert" style={s.itemDetail}>{error}</Text>}
      <TourTarget name="calendar-dates" style={k.week}>
        <Pressable accessibilityRole="button" accessibilityLabel="Предыдущая неделя" onPress={() => shiftWeek(-7)} style={k.edge}><ChevronLeft color={c.brandDark} size={17} /></Pressable>
        <ScrollView ref={days} horizontal style={k.flex} showsHorizontalScrollIndicator={false} keyboardShouldPersistTaps="handled" contentContainerStyle={k.weekStrip}>
          {weekDays.map(date => {
            const value = iso(date);
            const active = value === selected;
            const periods = periodOn(value);
            const mark = periods[0]?.type;
            return (
              <Pressable key={value} accessibilityRole="button" accessibilityLabel={[capital(longDay.format(date)), ...periods.map(period => period.title)].join(', ')}
                accessibilityState={{ selected: active }} onPress={() => openDay(date)} style={[k.weekDay, mark === 'holiday' && k.holiday, mark === 'vacation' && k.vacation, active && k.weekActive]}>
                <Text style={[k.weekName, weekday(date) >= 5 && k.weekend, active && k.activeCopy]}>{weekdays[weekday(date)]}</Text>
                <Text style={[k.weekNumber, active && k.activeCopy]}>{date.getDate()}</Text>
              </Pressable>
            );
          })}
        </ScrollView>
        <Pressable accessibilityRole="button" accessibilityLabel="Следующая неделя" onPress={() => shiftWeek(7)} style={k.edge}><ChevronRight color={c.brandDark} size={17} /></Pressable>
      </TourTarget>
      {showForm && (
        <Reveal style={s.card}>
          <Text accessibilityRole="header" style={s.h2}>Новое событие</Text>
          <Text style={s.formLabel}>{capital(longDay.format(read(selected)))}</Text>
          <TextInput accessibilityLabel="Название события" value={title} onChangeText={setTitle} placeholder="Название события" placeholderTextColor={c.muted} maxLength={70} style={s.field} />
          <View style={s.stats}>
            <Action label="По времени" onPress={() => setDayOff(false)} kind={dayOff ? 'quiet' : 'primary'} />
            <Action label="Выходной" onPress={() => setDayOff(true)} kind={dayOff ? 'primary' : 'quiet'} />
          </View>
          {!dayOff && <TextInput accessibilityLabel="Время события" value={time} onChangeText={setTime} placeholder="Время, например 17:30" placeholderTextColor={c.muted} maxLength={5} style={s.field} />}
          <View style={s.stats}>
            <Action label="Школьный" onPress={() => setCalendar('school')} kind={calendar === 'school' ? 'primary' : 'quiet'} />
            <Action label="Семейный" onPress={() => setCalendar('family')} kind={calendar === 'family' ? 'primary' : 'quiet'} />
          </View>
          <Text style={s.formLabel}>Значок события</Text>
          <ScrollView horizontal showsHorizontalScrollIndicator>
            {activities.map(([symbol, name]) => <Pressable key={name} accessibilityRole="button" accessibilityLabel={name}
              accessibilityState={{ selected: activityIcon(title, icon) === symbol }}
              onPress={() => setIcon(icon === symbol ? undefined : symbol)}
              style={[k.filter, activityIcon(title, icon) === symbol && k.choiceActive]}>
              <ActivityMark symbol={symbol} size={19} />
            </Pressable>)}
          </ScrollView>
          <Action label="Сохранить событие" onPress={() => void addEvent()} disabled={!canSave || busy} />
        </Reveal>
      )}
      <View style={!compact ? k.layoutWide : k.layout}>
        {showMonths && <View style={[k.monthCard, !compact && k.left]}>
          <View style={k.monthTop}>
            <Text style={s.itemTitle}>Месяцы</Text>
            <View style={k.monthTools}>
              <Pressable accessibilityRole="button" accessibilityLabel="Предыдущий месяц" disabled={monthIndex === 0} onPress={() => scrollMonth(monthIndex - 1)} style={k.edge}><ChevronLeft size={18} color={c.brandDark} /></Pressable>
              <Pressable accessibilityRole="button" accessibilityLabel="Сегодня" onPress={() => choose(origin)} style={k.today}><Text style={s.textLink}>Сегодня</Text></Pressable>
              <Pressable accessibilityRole="button" accessibilityLabel="Следующий месяц" disabled={monthIndex === monthOffsets.length - 1} onPress={() => scrollMonth(monthIndex + 1)} style={k.edge}><ChevronRight size={18} color={c.brandDark} /></Pressable>
            </View>
          </View>
          <ScrollView ref={months} testID="month-scroll" style={k.monthList} nestedScrollEnabled showsVerticalScrollIndicator
            onContentSizeChange={() => {
              if (monthPositioned.current) return;
              monthPositioned.current = true;
              months.current?.scrollTo({ y: monthIndex * monthHeight, animated: false });
            }}
            onScroll={event => {
              if (monthPositioned.current) setMonthIndex(Math.max(0, Math.min(monthOffsets.length - 1, Math.round(event.nativeEvent.contentOffset.y / monthHeight))));
            }} scrollEventThrottle={48}>
            {monthOffsets.map((offset, index) => {
              if (Math.abs(index - monthIndex) > 2) return <View key={offset} style={k.monthPlaceholder} />;
              const month = monthFor(offset);
              const blanks = weekday(month);
              const count = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
              return (
                <View key={offset} style={k.month}>
                  <Text accessibilityRole="header" style={k.monthTitle}>{capital(monthName.format(month))}</Text>
                  <View style={k.gridRow}>{weekdays.map((name, index) => <Text key={name} style={[k.weekday, index >= 5 && k.weekend]}>{name}</Text>)}</View>
                  {Array.from({ length: 6 }, (_, row) => (
                    <View key={row} style={k.gridRow}>
                      {weekdays.map((name, col) => {
                        const number = row * 7 + col + 1 - blanks;
                        if (number < 1 || number > count) return <View key={name} style={k.cell} />;
                        const date = move(month, number - 1);
                        const value = iso(date);
                        const active = selected === value;
                        const periods = periodOn(value);
                        const mark = periods[0]?.type;
                        const dayItems = [...events.filter(item => item.date === value), ...familyOn(value)];
                        const symbols = dayItems.map(item => activityIcon(item.title, 'icon' in item ? item.icon as string : undefined));
                        const symbol = symbols.includes('🏆') ? '🏆' : symbols.find(Boolean);
                        const event = dayItems.length > 0;
                        return (
                          <View key={name} style={k.cell}>
                            <Pressable accessibilityRole="button" accessibilityLabel={[capital(longDay.format(date)), 'календарь', ...periods.map(period => period.title)].join(', ')}
                              accessibilityState={{ selected: active }} onPress={() => openDay(date, true)}
                              style={({ pressed }) => [k.date, value === today && k.todayDate, mark === 'holiday' && k.holiday, mark === 'vacation' && k.vacation, active && k.dateActive, pressed && s.pressed]}>
                              <Text style={[k.dateCopy, col >= 5 && k.weekend, active && k.activeCopy]}>{number}</Text>
                              {symbol ? <ActivityMark symbol={symbol} size={13} /> : (event || mark) && <View style={[k.dot, mark === 'holiday' && k.holidayDot, mark === 'vacation' && k.vacationDot, active && k.activeDot]} />}
                            </Pressable>
                          </View>
                        );
                      })}
                    </View>
                  ))}
                </View>
              );
            })}
          </ScrollView>
          <View style={k.legend}><View style={[k.swatch, k.holiday]} /><Text style={s.itemDetail}>Праздник</Text>
            <View style={[k.swatch, k.vacation]} /><Text style={s.itemDetail}>Каникулы</Text></View>
        </View>}
        <View style={[k.planCard, !compact && k.right]}>
          <Reveal key={selected} style={k.plan}>
            <View style={k.planHead}>
              <View style={k.flex}><Text accessibilityRole="header" style={s.h2}>{capital(longDay.format(read(selected)))}</Text><Text style={s.itemDetail}>План на день</Text></View>
              <Image source={foxWelcome} style={k.fox} resizeMode="contain" accessible={false} />
            </View>
            <View style={s.stats}>
              {([{ id: 'all', label: 'Все' }, { id: 'school', label: 'Школа' }, { id: 'family', label: 'Семья' }] as const).map(item => (
                <Pressable key={item.id} accessibilityRole="button" accessibilityState={{ selected: source === item.id }}
                  onPress={() => setSource(item.id)} style={[k.filter, source === item.id && k.choiceActive]}>
                  <Text style={s.textLink}>{item.label}</Text>
                </Pressable>
              ))}
            </View>
            {rows.length ? rows.map((event, index) => (
              <Reveal key={event.id} delay={Math.min(index, 5) * 30} sideways style={k.timeline}>
                <View style={k.timelineWhen}><Text style={k.when}>{event.time || (event.allDay ? 'Весь день' : 'Сегодня')}</Text>
                  <View style={[k.marker, event.source === 'family' && k.familyMarker]} /></View>
                <View style={[k.event, event.source === 'family' && k.familyEvent]}>
                  {event.detail === 'Поручение выполнено' ? <Check size={19} color={c.done} />
                    : activityIcon(event.title,event.icon) ? <ActivityMark symbol={activityIcon(event.title,event.icon)!} size={24} />
                    : <Illustration kind={event.allDay ? 'calendar' : event.source === 'family' ? 'family' : 'notebook'} size={28} />}
                  <View style={k.flex}><Text style={s.itemTitle}>{event.title}</Text><Text style={s.itemDetail}>{event.detail}</Text>
                    {event.link && <Text accessibilityRole="link" style={s.textLink} onPress={() => {
                      if (event.link) void Linking.openURL(event.link);
                    }}>{event.sourceLabel}</Text>}
                  </View>
                </View>
              </Reveal>
            )) : <Text style={s.empty}>На этот день ничего не запланировано.</Text>}
          </Reveal>
        </View>
      </View>
    </>
  );
}

const k = StyleSheet.create({
  flex: { flex: 1, minWidth: 0 },
  iconButton: { width: 48, height: 48, borderRadius: 17, alignItems: 'center', justifyContent: 'center', backgroundColor: c.blueLight },
  week: { flexDirection: 'row', alignItems: 'center', gap: 3, borderRadius: 22, backgroundColor: '#FFFFFF', paddingVertical: 8, borderWidth: 1, borderColor: c.line },
  weekStrip: { gap: 6, paddingHorizontal: 2 },
  edge: { width: 36, minHeight: 44, alignItems: 'center', justifyContent: 'center' },
  weekDay: { width: 43, height: 55, borderRadius: 13, alignItems: 'center', justifyContent: 'center', gap: 2, backgroundColor: '#EDF3FE' },
  weekActive: { backgroundColor: c.brandDark },
  weekName: { color: c.secondary, fontSize: 10, fontWeight: '800' },
  weekNumber: { color: c.ink, fontSize: 17, fontWeight: '900' },
  weekend: { color: '#964A32' }, activeCopy: { color: '#FFFFFF' },
  layout: { gap: 12 }, layoutWide: { flexDirection: 'row', alignItems: 'flex-start', gap: 16 }, left: { flex: 1, minWidth: 0 }, right: { flex: 1.1, minWidth: 0 },
  monthCard: { backgroundColor: '#FFFFFF', borderRadius: 24, padding: 10, borderColor: c.line, borderWidth: 1, overflow: 'hidden' },
  monthTop: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingHorizontal: 7, borderBottomWidth: 1, borderColor: c.line },
  monthTools: { flexDirection: 'row', alignItems: 'center' }, today: { paddingHorizontal: 5, minHeight: 44, justifyContent: 'center' },
  monthList: { height: monthHeight, flexGrow: 0 },
  legend: { flexDirection: 'row', alignItems: 'center', gap: 7, marginHorizontal: 6, paddingTop: 7, paddingBottom: 3 },
  swatch: { width: 13, height: 13, borderRadius: 4 },
  monthPlaceholder: { height: monthHeight },
  month: { height: monthHeight, paddingHorizontal: 4, paddingTop: 8, borderBottomWidth: 1, borderColor: c.line },
  monthTitle: { marginLeft: 4, color: c.ink, fontSize: 16, fontWeight: '900', lineHeight: 36 },
  gridRow: { flexDirection: 'row' },
  weekday: { flex: 1, textAlign: 'center', color: c.secondary, lineHeight: 25, fontSize: 11, fontWeight: '800' },
  cell: { flex: 1, height: 45, alignItems: 'center', justifyContent: 'center' },
  date: { width: '98%', maxWidth: 48, height: 44, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
  todayDate: { backgroundColor: '#DFEBFD' }, holiday: { backgroundColor: '#FFE2AE' }, vacation: { backgroundColor: '#CFE5FD' }, dateActive: { backgroundColor: c.brandDark },
  dateCopy: { fontSize: 14, fontWeight: '800', color: c.ink },
  dot: { width: 4, height: 4, borderRadius: 2, backgroundColor: c.brandDark, position: 'absolute', bottom: 6 },
  holidayDot: { backgroundColor: '#A65322' }, vacationDot: { backgroundColor: '#3068A9' }, activeDot: { backgroundColor: '#FFDA9B' },
  planCard: { borderRadius: 24, backgroundColor: '#FFFFFF', borderWidth: 1, borderColor: c.line },
  plan: { padding: 14, gap: 8 }, planHead: { flexDirection: 'row', alignItems: 'center', minHeight: 65 },
  fox: { width: 78, height: 78, marginTop: -6 },
  filter: { minHeight: 40, borderRadius: 14, backgroundColor: '#EDF3FE', paddingHorizontal: 13, justifyContent: 'center' },
  choiceActive: { backgroundColor: '#DAE8FF' },
  timeline: { flexDirection: 'row', alignItems: 'stretch', gap: 6 },
  timelineWhen: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 4, width: 64, paddingLeft: 2 },
  when: { fontSize: 10, color: c.secondary, fontWeight: '800' },
  marker: { backgroundColor: '#4779C0', width: 6, height: 6, borderRadius: 3 }, familyMarker: { backgroundColor: '#BD643B' },
  event: { flex: 1, flexDirection: 'row', gap: 8, alignItems: 'center', minHeight: 55, borderRadius: 14, padding: 10, backgroundColor: '#E9F2FE' },
  familyEvent: { backgroundColor: '#FFF2EA' },
});
