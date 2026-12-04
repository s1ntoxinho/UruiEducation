import { LinearGradient } from 'expo-linear-gradient';
import {
  ArrowLeft, ArrowRight, Check, ChevronRight, Gift, MapPin, ShieldCheck, Plus, X,
} from 'lucide-react-native';
import type { LucideIcon } from 'lucide-react-native';
import { useState } from 'react';
import type { ReactNode } from 'react';
import { Animated, Image, Linking, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { Text, TextInput } from './Typography';
import { dayLabel, homework, localDay } from './demo';
import type { DemoState, Role } from './demo';
import { ArrivingIllustration, Illustration } from './Illustration';
import { MotionPressable, Reveal, useAnimatedProgress, useIllustrationEntrance } from './motion';
import { palette as c, styles as s } from './theme';
import { TourTarget } from './Tour';
import { RefreshButton } from './Refresh';
import { BrandLogo } from './BrandLogo';
import { Confetti } from './Confetti';
import { clothingAdvice, temperature, WEATHER_CITY, WEATHER_SOURCE, weatherKind } from './weather';
import type { useWeather } from './weather';

export const foxWelcome = require('./assets/urui-wave.webp');
export const foxPrize = require('./assets/urui-celebrate.webp');
const govtUrl = 'https://sgo.e-yakutia.ru/';
type WeatherState = ReturnType<typeof useWeather>;

const weatherArt = {
  sun: require('./assets/weather/sun.png'),
  mixed: require('./assets/weather/mixed.png'),
  cloud: require('./assets/weather/cloud.png'),
  snow: require('./assets/weather/snow.png'),
  rain: require('./assets/weather/rain.png'),
  storm: require('./assets/weather/storm.png'),
  fog: require('./assets/weather/fog.png'),
};
const forecastWeekday = new Intl.DateTimeFormat('ru-RU', { weekday: 'short' });
const forecastDate = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long' });
function weatherImage(code: number) {
  return weatherArt[weatherKind(code).icon];
}

export function ConditionArt({ code, size }: { code: number; size: number }) {
  return <Image source={weatherImage(code)} resizeMode="contain" accessible={false} style={{ width: size, height: size }} />;
}

function ForecastArt({ code }: { code: number }) {
  const motion = useIllustrationEntrance();
  return <Animated.Image source={weatherImage(code)} resizeMode="contain" accessible={false} style={[x.weatherArt, motion]} />;
}

export function Action({ label, onPress, icon: Icon, kind = 'primary', disabled = false }: {
  label: string; onPress: () => void; icon?: LucideIcon; kind?: 'primary' | 'quiet'; disabled?: boolean;
}) {
  return (
    <MotionPressable accessibilityRole="button" disabled={disabled} onPress={onPress}
      style={[x.action, kind === 'quiet' && x.quiet, disabled && s.disabled]}>
      {Icon && <Icon color={kind === 'quiet' ? c.brandDark : '#FFFFFF'} size={19} />}
      <Text style={[x.actionText, kind === 'quiet' && x.quietText]}>{label}</Text>
    </MotionPressable>
  );
}

export function WelcomeScreen({ compact, enter, cancel }: { compact: boolean; enter: (role: Role) => void; cancel?: () => void }) {
  const [failed, setFailed] = useState(false);
  const mascot = useIllustrationEntrance();
  return (
    <ScrollView contentContainerStyle={[x.welcomeRoot, !compact && x.welcomeWide]} showsVerticalScrollIndicator={false}>
      <Reveal style={[x.welcomeCard, !compact && x.welcomeCardWide]}>
        <LinearGradient colors={['#E1F2FF', '#BAD5FB', '#D9E8FE']} start={{ x: 0, y: 0.1 }} end={{ x: 1, y: 1 }}
          style={[x.welcomeArt, !compact && x.welcomeArtWide]}>
          <View style={x.welcomeHalo} /><View style={x.welcomeHaloInner} />
          <View style={x.welcomeSticker} pointerEvents="none"><ArrivingIllustration kind="backpack" size={74} /></View>
          <Animated.Image source={foxWelcome} resizeMode="contain" accessibilityLabel="Уруй машет лапой" style={[x.welcomeFox, mascot]} />
          <View style={x.welcomeArtCopy}>
            <Text style={x.welcomeArtTitle}>Привет, я Уруй!</Text>
          </View>
        </LinearGradient>
        <View style={x.welcomeCopy}>
          {cancel && <Pressable accessibilityRole="button" accessibilityLabel="Назад" style={x.back} onPress={cancel}>
            <ArrowLeft size={20} color={c.ink} />
          </Pressable>}
          <BrandLogo height={46} />
          <Text accessibilityRole="header" style={x.welcomeTitle}>Войти в Уруй</Text>
          <Text style={x.body}>Войдите через Госуслуги на официальной странице школьного дневника.</Text>
          <Action label="Войти через Госуслуги" icon={ShieldCheck} onPress={() => {
            setFailed(false);
            void Linking.openURL(govtUrl).catch(() => setFailed(true));
          }} />
          {failed && <Text accessibilityLiveRegion="polite" style={x.body}>Не удалось открыть «Сетевой город». Попробуйте ещё раз.</Text>}
          <Text style={x.note}>Посмотреть демо</Text>
          <View style={x.wrap}>
            <Action label="Я школьник" kind="quiet" onPress={() => enter('student')} />
            <Action label="Я родитель" kind="quiet" onPress={() => enter('parent')} />
          </View>
        </View>
      </Reveal>
    </ScrollView>
  );
}

export const getGoals = (data: DemoState) => [
  ...homework.map(item => ({ label: item.title, complete: data.taskCompletions.includes(item.id) })),
  { label: 'Проверка знаний', complete: (data.report?.score ?? 0) >= 2 },
];

export function GoalCard({ data, open }: { data: DemoState; open: () => void }) {
  const goals = getGoals(data);
  const complete = goals.filter(item => item.complete).length;
  const percent = Math.round(100 * complete / goals.length);
  const track = useAnimatedProgress(percent);
  const reward = data.giftOffer ? 'Подарок ждёт выбора' : data.reward?.title ?? 'Подарок ещё не выбран';
  const mascot = useIllustrationEntrance();
  return (
    <MotionPressable accessibilityRole="button" accessibilityLabel={`Цель ребёнка. ${reward}. ${percent}%`} onPress={open}>
      <LinearGradient colors={['#193C83', '#265CB1', '#477DCB']} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={x.goal}>
        <View style={x.goalOrb} /><Animated.Image source={foxPrize} style={[x.goalFox, mascot]} resizeMode="contain" accessible={false} />
        <View style={x.goalContent}>
          <View style={x.row}><Illustration kind="gift" size={22} /><Text style={x.whiteEyebrow}>{data.reward?.claimed ? 'Приз вручён' : 'Цель ребёнка'}</Text></View>
          <Text style={x.goalTitle}>{reward}</Text>
          <View style={x.goalProgress}
            accessibilityRole="progressbar" accessibilityLabel="Прогресс цели" accessibilityValue={{ min: 0, max: 100, now: percent }}>
            <View style={x.goalTrack}><Animated.View style={[x.goalFill, { width: track }]} /></View><Text style={x.goalPercent}>{percent}%</Text>
          </View>
          <Text style={x.whiteSub}>{complete} из {goals.length} шагов выполнено</Text>
        </View>
        <View style={x.goalArrow}><ChevronRight color="#FFFFFF" size={20} /></View>
      </LinearGradient>
    </MotionPressable>
  );
}

export function GoalDetails({ data, addGift, removeGift, offerGifts, chooseGift, closeGiftOffer, claim, practice }: {
  data: DemoState;
  addGift: (title: string) => void;
  removeGift: (title: string) => void;
  offerGifts: () => void;
  chooseGift: (offerId: string, position: number) => void;
  closeGiftOffer: (offerId: string) => void;
  claim: () => void;
  practice: () => void;
}) {
  const goals = getGoals(data);
  const allDone = goals.every(item => item.complete);
  const [draft, setDraft] = useState('');
  const { giftOffer: pending, reward } = data;
  const prizeStatus = pending ? 'Подарок ждёт выбора' : reward ? `Приз · ${reward.title}` : 'Подарок ещё не выбран';
  const isParent = data.role === 'parent';
  const options = data.giftDraft ?? [];
  const name = draft.trim();
  const canAdd = Boolean(name) && options.length < 6
    && options.every(choice => choice.toLocaleLowerCase() !== name.toLocaleLowerCase());
  const appendGift = () => {
    if (!canAdd) return;
    addGift(name);
    setDraft('');
  };
  return (
    <View style={x.panel}>
      {allDone && <Confetti />}
      <TourTarget name="family-prize" style={x.goalDetailsTop}>
        <View style={x.flex}><Text accessibilityRole="header" style={s.h2}>Цель ребёнка</Text><Text style={x.note}>{prizeStatus}</Text></View>
        <ArrivingIllustration kind="gift" size={60} />
      </TourTarget>
      {goals.map(item => (
        <View key={item.label} style={x.goalStep}>
          <View style={[x.tinyCheck, item.complete && x.checked]}>{item.complete && <Check size={15} color="#FFFFFF" />}</View>
          <Text style={[s.itemTitle, x.flex]}>{item.label}</Text><Text style={x.note}>{item.complete ? 'Готово' : 'Впереди'}</Text>
        </View>
      ))}
      {!data.reward?.claimed && (pending ? (
        <View style={x.giftOptions}>
          <Text style={s.formLabel}>{isParent ? 'Предложенные подарки' : 'Выбери подарок'}</Text>
          {isParent ? (
            <>
              <Text style={x.note}>Ребёнок выберет один подарок.</Text>
              {pending.choices.map(choice => <Text key={choice} style={s.itemTitle}>{choice}</Text>)}
              <Action label="Закрыть список" kind="quiet" onPress={() => closeGiftOffer(pending.id)} />
            </>
          ) : pending.choices.map((choice, position) => (
            <Action key={choice} label={choice} icon={Gift} kind="quiet" onPress={() => chooseGift(pending.id, position)} />
          ))}
        </View>
      ) : isParent && (
        <View style={x.giftOptions}>
          <Text style={s.formLabel}>Предложить подарки</Text>
          {options.map(choice => (
            <View key={choice} style={x.draftGift}>
              <Text style={[s.itemTitle, x.flex]}>{choice}</Text>
              <Pressable accessibilityRole="button" accessibilityLabel={`Убрать подарок «${choice}»`}
                style={x.removeGift} onPress={() => removeGift(choice)}>
                <X size={20} color={c.brandDark} />
              </Pressable>
            </View>
          ))}
          <TextInput style={s.field} accessibilityLabel="Название подарка" placeholder="Например, книга"
            value={draft} onChangeText={setDraft} maxLength={60}
            onSubmitEditing={appendGift} returnKeyType="done" />
          <Action label="Добавить подарок" icon={Plus} kind="quiet" disabled={!canAdd} onPress={appendGift} />
          {options.length === 1 && <Text style={x.note}>Добавьте ещё один подарок, чтобы ребёнок мог выбрать.</Text>}
          {options.length > 0 && <Action label="Отправить ребёнку" disabled={options.length < 2}
            onPress={() => { offerGifts(); setDraft(''); }} />}
          {options.length === 6 && <Text style={x.note}>В списке шесть подарков.</Text>}
        </View>
      ))}
      {isParent && !pending && allDone && reward && !reward.claimed && <Action label="Отметить вручение" icon={Gift} onPress={claim} />}
      {data.role === 'student' && !allDone && <Action label="К заданиям" onPress={practice} icon={ArrowRight} />}
      {allDone && <Text style={x.body}>{reward?.claimed ? 'Приз вручён.' : pending || !reward
        ? 'Все шаги выполнены. Осталось выбрать подарок.' : 'Все шаги выполнены. Приз отметит родитель.'}</Text>}
    </View>
  );
}

export function HomeScreen({ data, wide, weather, notice, tasks, calendar, openWeather, openChat, openGoal, openCalendar, openAssignments, openProfile, onRefresh }: {
  data: DemoState; wide: boolean; weather: WeatherState; notice: ReactNode; tasks: ReactNode; calendar: ReactNode; openWeather: () => void;
  openChat: () => void; openGoal: () => void; openCalendar: () => void; openAssignments: () => void; openProfile: () => void; onRefresh: () => void;
}) {
  const student = data.role === 'student';
  const today = data.events.filter(event => event.date === localDay());
  const done = homework.filter(item => data.taskCompletions.includes(item.id)).length;
  const current = weather.data?.current;
  const mascot = useIllustrationEntrance();
  return (
    <View style={x.home}>
      <Reveal style={x.hero}>
        <LinearGradient pointerEvents="none" colors={['#173B81', '#2D60AC', '#A9C9F5', '#EDF4FE']}
          locations={[0, 0.43, 0.74, 1]} style={StyleSheet.absoluteFill} />
        <View pointerEvents="none" style={x.homeHalo} />
        <View style={x.homeBar}>
          <BrandLogo inverse height={42} />
          <View style={x.row}>
            <RefreshButton onPress={onRefresh} dark />
            <MotionPressable accessibilityRole="button" accessibilityLabel="Профиль" onPress={openProfile} style={x.homeProfile}>
              <Illustration kind="family" size={31} />
            </MotionPressable>
          </View>
        </View>
        <View style={x.heroGreeting}>
          <View style={x.heroCopy}>
            <Text accessibilityRole="header" style={[x.homeTitle, wide && x.homeTitleWide]}>{student ? 'Привет, Саша!' : 'День Саши'}</Text>
            <Text style={x.whiteSub}>{dayLabel(0, true)}</Text>
            <MotionPressable accessibilityRole="button" onPress={openChat} style={x.chatLink}>
              <Illustration kind="chat" size={22} /><Text style={x.chatLinkLabel}>Написать Урую</Text>
            </MotionPressable>
          </View>
          <Animated.Image source={foxWelcome} style={[x.homeFox, wide && x.homeFoxWide, mascot]} resizeMode="contain" accessible={false} />
        </View>
        <View style={x.statStrip}>
          <Reveal delay={30} style={x.flex}><Stat label="Домашка" value={`${done}/${homework.length}`} detail="готово" art={<Illustration kind="backpack" size={39} />} tone="#E3EEFD" go={openAssignments} /></Reveal>
          <Reveal delay={60} style={x.flex}><Stat label="Календарь" value={String(today.length)} detail="события" art={<Illustration kind="calendar" size={39} />} tone="#F1F4FD" go={openCalendar} /></Reveal>
          <Reveal delay={90} style={x.flex}><Stat label="Погода" value={current ? temperature(current.temperature) : '—'} detail={WEATHER_CITY}
            art={<ConditionArt code={current?.code ?? 2} size={43} />} tone="#E2F0FD" go={openWeather} /></Reveal>
        </View>
      </Reveal>
      <Reveal delay={110}><TourTarget name="home-goal"><GoalCard data={data} open={openGoal} /></TourTarget></Reveal>
      <Reveal delay={140} style={x.homeSections}>
        {notice}
        <View style={wide ? s.split : x.homeSections}>
          <View style={wide && s.left}>{tasks}</View><View style={wide && s.right}>{calendar}</View>
        </View>
      </Reveal>
    </View>
  );
}

function Stat({ label, value, detail, art, tone, go }: {
  label: string; value: string; detail: string; art: ReactNode; tone: string; go: () => void;
}) {
  return (
    <MotionPressable accessibilityRole="button" accessibilityLabel={label + ', ' + value} onPress={go} style={x.stat}>
      <View style={[x.statIcon, { backgroundColor: tone }]}>{art}</View>
      <Text style={x.statLabel}>{label}</Text><Text style={x.statValue}>{value}</Text><Text style={x.note}>{detail}</Text>
    </MotionPressable>
  );
}

export function WeatherScreen({ state, back, schoolWeather, onRefresh }: {
  state: WeatherState; back: () => void; schoolWeather: ReactNode; onRefresh: () => void;
}) {
  const [index, setIndex] = useState(0);
  const data = state.data;
  const selected = data?.days[index] ?? data?.days[0];
  const current = index === 0 ? data?.current : null;
  const code = current?.code ?? selected?.code;
  const feels = current?.feels ?? selected?.feelsLow;
  const selectedDate = selected ? forecastDate.format(new Date(selected.date + 'T12:00:00')) : null;
  return (
    <View style={x.weather}>
      <View style={x.weatherHead}>
        <MotionPressable accessibilityRole="button" accessibilityLabel="Назад на главную" onPress={back} style={x.back}>
          <ArrowLeft size={21} color={c.ink} />
        </MotionPressable>
        <View style={x.flex}><Text accessibilityRole="header" style={[s.h1, s.h1Compact]}>Погода</Text>
          <View style={x.row}><MapPin size={13} color="#28578A" /><Text style={x.note}>{WEATHER_CITY}</Text></View>
        </View>
        <RefreshButton onPress={onRefresh} />
        <Image source={foxWelcome} resizeMode="contain" accessible={false} style={x.weatherAvatar} />
      </View>
      <View style={x.skyPanel}>
        <LinearGradient pointerEvents="none" colors={['#1F4D91', '#3777BC', '#83B7ED']}
          start={{ x: 0, y: 0 }} end={{ x: 0.95, y: 1 }} style={StyleSheet.absoluteFill} />
        <TourTarget name="weather-forecast" style={x.forecastStrip}>
          <Text accessibilityRole="header" style={x.forecastHeading}>Прогноз по дням</Text>
          {!!data?.days.length && <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={x.forecastScroll}>
              {data.days.map((day, i) => {
                const date = new Date(day.date + 'T12:00:00');
                const active = i === index;
                const dayLabel = i === 0 ? 'Сегодня' : forecastWeekday.format(date);
                return (
                  <MotionPressable key={day.date} accessibilityRole="button" accessibilityLabel={i === 0 ? 'Сегодня' : forecastDate.format(date)}
                    accessibilityState={{ selected: active }} onPress={() => setIndex(i)}
                    style={[x.forecastDay, active && x.forecastSelected]}>
                    <ConditionArt code={day.code} size={26} />
                    <Text style={[x.forecastDate, active && x.forecastDateActive]}>{date.getDate()}</Text>
                    <Text style={[x.forecastWeekday, active && x.forecastDateActive]}>{dayLabel}</Text>
                  </MotionPressable>
                );
              })}
            </ScrollView>}
        </TourTarget>
        <Reveal key={index} style={x.weatherHero} sideways>
          <LinearGradient pointerEvents="none" colors={['#4686CB', '#25558E']}
            start={{ x: 0.05, y: 0.05 }} end={{ x: 1, y: 1 }} style={StyleSheet.absoluteFill} />
          <View pointerEvents="none" style={x.weatherOrb} />
          <View style={x.weatherNumbers}>
            {code !== undefined && <ForecastArt code={code} />}
            <View style={x.flex}>
              <Text style={x.whiteEyebrow}>{index === 0 ? 'Сейчас' : selectedDate}</Text>
              <Text style={x.weatherValue}>{current ? temperature(current.temperature) : selected ? temperature(selected.high) : '—'}</Text>
              <Text style={x.weatherLabel}>{code !== undefined ? weatherKind(code).label : state.failed ? 'Прогноз недоступен' : 'Загружаем прогноз'}</Text>
              {feels !== undefined && <Text style={x.whiteSub}>{current ? 'Ощущается как' : 'Минимум по ощущениям'} {temperature(feels)}</Text>}
            </View>
          </View>
        </Reveal>
      </View>
      {state.failed && <Action label="Обновить прогноз" onPress={onRefresh} kind="quiet" />}
      {data && (
        <>
          <Reveal delay={40} key={`metrics-${index}`} style={x.weatherMetrics}>
            <WeatherMetric art="wind" label="Ветер" value={`${(current?.wind ?? selected?.wind ?? 0).toFixed(1)} м/с`} />
            <WeatherMetric art="water" label={current ? 'Влажность' : 'Осадки'} value={percentText(current ? current.humidity : selected?.precipitation)} />
            <WeatherMetric art="temperature" label="За день" value={selected ? `${temperature(selected.low)} / ${temperature(selected.high)}` : '—'} />
          </Reveal>
          {feels !== undefined && code !== undefined && (
            <Reveal delay={70} key={`clothes-${index}`} style={x.clothes}>
              <ArrivingIllustration kind="sweater" size={71} />
              <View style={x.flex}><Text style={s.h2}>Что надеть</Text>
                <Text style={x.body}>{clothingAdvice(feels, code, current?.wind ?? selected?.wind ?? 0)}</Text></View>
            </Reveal>
          )}
        </>
      )}
      {schoolWeather}
      {data && index === 0 && data.hours.length > 0 && <Reveal style={x.panel}>
        <Text style={s.h2}>По часам</Text><ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={x.forecastScroll}>
          {data.hours.map(hour => <View key={hour.label} style={x.hour}><Text style={x.note}>{hour.label}</Text>
            <ConditionArt code={hour.code} size={32} /><Text style={s.itemTitle}>{temperature(hour.temperature)}</Text></View>)}
        </ScrollView>
      </Reveal>}
      {data && <Text accessibilityRole="link" style={x.source} onPress={() => void Linking.openURL(WEATHER_SOURCE)}>Источник прогноза · Open-Meteo</Text>}
    </View>
  );
}

function percentText(value: number | null | undefined) { return value == null ? '—' : `${value}%`; }

function WeatherMetric({ art, label, value }: { art: 'wind' | 'water' | 'temperature'; label: string; value: string }) {
  return <View style={x.weatherMetric}><Illustration kind={art} size={30} /><Text style={s.itemTitle}>{value}</Text><Text style={x.note}>{label}</Text></View>;
}

const x = StyleSheet.create({
  flex: { flex: 1, minWidth: 0 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 7 },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  action: { minHeight: 47, paddingHorizontal: 15, paddingVertical: 10, borderRadius: 16, backgroundColor: c.action, flexDirection: 'row',
    justifyContent: 'center', alignItems: 'center', gap: 7 },
  actionText: { color: '#FFFFFF', fontSize: 14, fontWeight: '800', textAlign: 'center' },
  quiet: { backgroundColor: c.blueLight },
  quietText: { color: c.brandDark },
  body: { color: c.secondary, fontSize: 14, lineHeight: 21 },
  note: { color: c.secondary, fontSize: 12, lineHeight: 18 },
  whiteEyebrow: { color: '#F2F7FF', fontSize: 12, fontWeight: '800', letterSpacing: 0.18 },
  whiteSub: { color: '#EDF5FF', fontSize: 12, lineHeight: 18 },
  welcomeRoot: { flexGrow: 1, padding: 15, justifyContent: 'center', alignItems: 'center', backgroundColor: c.canvas },
  welcomeWide: { padding: 30 },
  welcomeCard: { width: '100%', maxWidth: 940, backgroundColor: '#F8FBFF', borderRadius: 26, borderColor: c.line, borderWidth: 1, overflow: 'hidden' },
  welcomeCardWide: { flexDirection: 'row', minHeight: 518 },
  welcomeArt: { minHeight: 310, justifyContent: 'flex-end', overflow: 'hidden', position: 'relative', padding: 22 },
  welcomeArtWide: { width: '48%', minHeight: 518 },
  welcomeHalo: { position: 'absolute', width: 410, height: 410, borderRadius: 210, backgroundColor: 'rgba(238,248,255,0.45)', top: -54, right: -38 },
  welcomeHaloInner: { position: 'absolute', width: 313, height: 313, borderRadius: 170, backgroundColor: 'rgba(242,248,255,0.38)', top: 2, right: 12 },
  welcomeFox: { position: 'absolute', top: 13, right: 5, width: '81%', height: '78%' },
  welcomeSticker: { position: 'absolute', top: 53, left: 25, transform: [{ rotate: '-12deg' }] },
  welcomeArtCopy: { gap: 5 },
  welcomeArtTitle: { color: '#183A73', fontSize: 31, fontWeight: '900', letterSpacing: -0.7 },
  welcomeCopy: { flex: 1, padding: 23, gap: 13, justifyContent: 'center' },
  welcomeTitle: { color: c.ink, fontSize: 30, fontWeight: '900', letterSpacing: -0.8 },
  home: { gap: 16 },
  hero: { borderRadius: 30, overflow: 'hidden', position: 'relative', padding: 13, paddingBottom: 12, gap: 5 },
  homeBar: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingHorizontal: 5, zIndex: 2 },
  homeProfile: { width: 44, height: 44, borderRadius: 16, alignItems: 'center', justifyContent: 'center', backgroundColor: '#2D5BA1', borderWidth: 1, borderColor: '#91B6E7' },
  heroGreeting: { position: 'relative', minHeight: 131, justifyContent: 'center', paddingHorizontal: 5, paddingBottom: 5 },
  homeTitle: { color: '#FFFFFF', fontSize: 27, lineHeight: 33, fontWeight: '800', letterSpacing: -0.9 },
  homeTitleWide: { fontSize: 42, lineHeight: 50 },
  heroCopy: { alignItems: 'flex-start', width: '72%', gap: 5, zIndex: 1 },
  homeFox: { position: 'absolute', right: -4, bottom: -5, width: '51%', height: 149 },
  homeFoxWide: { width: 202, height: 190, right: 40, bottom: -8 },
  homeHalo: { position: 'absolute', right: -36, top: 60, width: 213, height: 213, borderRadius: 120, backgroundColor: 'rgba(220,234,255,0.25)' },
  chatLink: { minHeight: 39, flexDirection: 'row', gap: 6, alignItems: 'center', paddingHorizontal: 9, borderRadius: 13, backgroundColor: '#214887' },
  chatLinkLabel: { color: '#FFFFFF', fontSize: 12, fontWeight: '700' },
  statStrip: { flexDirection: 'row', gap: 8 },
  stat: { flex: 1, minWidth: 0, minHeight: 109, padding: 7, alignItems: 'center', justifyContent: 'center', gap: 3,
    backgroundColor: '#FFFFFF', borderColor: '#E8F0FC', borderWidth: 1, borderRadius: 25, boxShadow: '0 5px 14px rgba(27, 70, 131, 0.13)' },
  statIcon: { width: 44, height: 43, borderRadius: 16, alignItems: 'center', justifyContent: 'center' },
  statLabel: { fontSize: 11, color: c.ink, fontWeight: '700' },
  statValue: { fontSize: 21, lineHeight: 25, color: c.ink, fontWeight: '800' },
  goal: { position: 'relative', borderRadius: 25, overflow: 'hidden', minHeight: 127, flexDirection: 'row', padding: 14, alignItems: 'center' },
  goalOrb: { position: 'absolute', width: 155, height: 155, bottom: -62, left: -32, borderRadius: 80, backgroundColor: '#547FC4' },
  goalFox: { width: '26%', maxWidth: 159, height: 111, marginLeft: -7, marginRight: 4 },
  goalContent: { flex: 1, minWidth: 0, gap: 5 },
  goalTitle: { color: '#FFFFFF', fontSize: 23, lineHeight: 27, fontWeight: '900', letterSpacing: -0.35 },
  goalProgress: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  goalTrack: { flex: 1, backgroundColor: '#618AD0', height: 8, borderRadius: 9, overflow: 'hidden' },
  goalFill: { height: '100%', backgroundColor: '#FCD88E', borderRadius: 9 },
  goalPercent: { color: '#FFFFFF', fontSize: 12, fontWeight: '900' },
  goalArrow: { width: 33, height: 33, marginLeft: 7, borderRadius: 14, justifyContent: 'center', alignItems: 'center', backgroundColor: '#2E5DA5' },
  goalDetailsTop: { flexDirection: 'row', alignItems: 'center', gap: 7 },
  giftOptions: { gap: 8, marginTop: 6 },
  draftGift: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  removeGift: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  goalStep: { flexDirection: 'row', alignItems: 'center', gap: 8, minHeight: 37 },
  tinyCheck: { borderColor: c.line, borderWidth: 1, width: 24, height: 24, borderRadius: 8, alignItems: 'center', justifyContent: 'center' },
  checked: { backgroundColor: c.done, borderColor: c.done },
  homeSections: { gap: 13 },
  panel: { borderWidth: 1, borderColor: c.line, backgroundColor: '#FFFFFF', borderRadius: 22, padding: 14, gap: 9 },
  weather: { gap: 12 }, weatherHead: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  weatherAvatar: { width: 51, height: 51, borderRadius: 16, backgroundColor: '#E6F1FE' },
  skyPanel: { borderRadius: 28, overflow: 'hidden', padding: 13, gap: 11 },
  forecastStrip: { gap: 10 },
  forecastHeading: { color: '#FFFFFF', fontSize: 15, fontWeight: '700', paddingLeft: 3 },
  back: { width: 45, height: 45, borderRadius: 15, backgroundColor: '#FFFFFF', borderWidth: 1, borderColor: c.line, alignItems: 'center', justifyContent: 'center', alignSelf: 'flex-start' },
  weatherHero: { minHeight: 143, borderRadius: 22, padding: 12, overflow: 'hidden', position: 'relative',
    borderWidth: 1, borderColor: '#A1C4F1', boxShadow: '0 7px 20px rgba(16, 65, 85, 0.22)' },
  weatherOrb: { position: 'absolute', left: -32, bottom: -67, width: 206, height: 206, backgroundColor: 'rgba(191,216,255,0.23)', borderRadius: 112 },
  weatherNumbers: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: 9 },
  weatherArt: { width: '43%', maxWidth: 184, height: 116, alignItems: 'center', justifyContent: 'center' },
  weatherValue: { color: '#FFFFFF', fontSize: 46, lineHeight: 49, fontWeight: '800', letterSpacing: -1.5 },
  weatherLabel: { color: '#FFFFFF', fontSize: 15, fontWeight: '700' },
  weatherMetrics: { flexDirection: 'row', gap: 8 },
  weatherMetric: { flex: 1, alignItems: 'center', minHeight: 79, padding: 6, gap: 2, justifyContent: 'center', backgroundColor: '#FFFFFF', borderRadius: 17, borderWidth: 1, borderColor: c.line },
  clothes: { flexDirection: 'row', alignItems: 'center', gap: 8, backgroundColor: '#E6F1FF', borderRadius: 22, padding: 12 },
  forecastScroll: { gap: 8 },
  hour: { minWidth: 65, backgroundColor: '#EAF4FF', borderRadius: 15, gap: 5, alignItems: 'center', padding: 8 },
  forecastDay: { width: 59, height: 72, alignItems: 'center', justifyContent: 'center', gap: 2, borderRadius: 19,
    backgroundColor: 'rgba(238,248,255,0.16)', borderWidth: 1, borderColor: 'rgba(255,255,255,0.27)' },
  forecastSelected: { backgroundColor: '#F6FBFF', borderColor: '#FFFFFF' },
  forecastDate: { color: '#FFFFFF', fontSize: 17, lineHeight: 20, fontWeight: '800' },
  forecastWeekday: { color: '#FFFFFF', fontSize: 10, fontWeight: '600' },
  forecastDateActive: { color: '#28578A' },
  source: { color: c.brandDark, fontSize: 12, paddingVertical: 9 },
});
