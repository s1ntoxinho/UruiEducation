import { LinearGradient } from 'expo-linear-gradient';
import { ArrowUp, ChevronRight, Sparkles } from 'lucide-react-native';
import { useEffect, useRef, useState } from 'react';
import type { ComponentRef } from 'react';
import { Animated, Image, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { Text, TextInput } from './Typography';
import { foxWelcome } from './Experience';
import { ArrivingIllustration, Illustration } from './Illustration';
import { MotionPressable, Reveal, useIllustrationEntrance } from './motion';
import type { CalendarAction, DemoState, HomeworkAssignment, Role, Route } from './demo';
import { getTutorReply, homeworkHelp } from './studyChat';
import type { TutorReply } from './studyChat';
import { palette as c, styles as s } from './theme';
import { TourTarget } from './Tour';
import { RefreshScrollView } from './Refresh';
import { releaseVoice, useVoiceRecorder, VoiceControls, VoicePlayback } from './VoiceMessage';
import { miniAppOrigin, openBotChat } from './telegramMiniApp';
import type { VoiceClip } from './VoiceMessage';

const fox = require('./assets/urui-fox.png');

const prompts = [
  { title: 'Объясни дроби', art: 'notebook' },
  { title: 'Что задали?', art: 'book' },
  { title: 'Что сегодня?', art: 'calendar' },
  { title: 'Какие поручения?', art: 'family' },
] as const;

type ChatTurn = { id: number; question: string; reply: TutorReply | null; voice?: VoiceClip };
type Conversation = ChatTurn[];

type StudyHandlers = {
  /** The child finished working through an assignment with the assistant. */
  onSolved?: (id: HomeworkAssignment['id']) => void;
  /** The assistant asked to add, move or cancel an event in the app calendar. */
  onCalendarChange?: (change: CalendarAction) => void;
};

export function useStudyChat(data: DemoState, handlers: StudyHandlers = {}) {
  const [chats, setChats] = useState<Record<Role, Conversation>>({ student: [], parent: [] });
  const activeRequests = useRef(new Set<Role>());
  const nextId = useRef(0);
  const recordings = useRef(new Set<string>());
  const pendingHelp = useRef<HomeworkAssignment['id'] | null>(null);
  useEffect(() => {
    const entries = recordings.current;
    return () => { entries.forEach(releaseVoice); entries.clear(); };
  }, []);

  function append(role: Role, question: string, reply: TutorReply | null, voice?: VoiceClip) {
    const id = nextId.current++;
    setChats(current => ({ ...current, [role]: [...current[role], { id, question, reply, voice }] }));
    return id;
  }

  function openHomeworkHelp(assignment: HomeworkAssignment) {
    if (data.role !== 'student') return;
    const { question, reply } = homeworkHelp(assignment);
    pendingHelp.current = assignment.id;
    append(data.role, question, reply);
  }

  async function send(question: string, voice?: VoiceClip) {
    const { role } = data;
    const message = question.trim();
    if (!message || activeRequests.current.has(role)) {
      if (voice) releaseVoice(voice.uri);
      return;
    }
    activeRequests.current.add(role);
    if (voice) recordings.current.add(voice.uri);

    const previousTurns = chats[role].flatMap(turn => turn.reply ? [{ question: turn.question, reply: turn.reply }] : []);
    const id = append(role, message, null, voice);
    let reply: TutorReply;
    try {
      reply = await getTutorReply(message, previousTurns, data);
    } catch {
      reply = { text: 'Не получилось ответить. Попробуй отправить вопрос ещё раз.', source: 'demo' };
    } finally {
      activeRequests.current.delete(role);
    }
    setChats(current => ({ ...current, [role]: current[role].map(turn => turn.id === id ? { ...turn, reply } : turn) }));
    if (reply.calendarChange) handlers.onCalendarChange?.(reply.calendarChange);
    const solved = pendingHelp.current;
    if (solved) {
      pendingHelp.current = null;
      handlers.onSolved?.(solved);
    }
  }

  return { conversation: chats[data.role], send, openHomeworkHelp };
}

function Avatar() {
  return <View style={a.avatar}><Image source={fox} accessible={false} style={a.avatarArt} resizeMode="contain" /></View>;
}

function UserMessage({ text, voice }: { text: string; voice?: VoiceClip }) {
  return (
    <View style={a.userBubble}>
      {voice && <VoicePlayback clip={voice} inverse />}
      <Text selectable style={voice ? a.transcriptText : a.userText}>{text}</Text>
    </View>
  );
}

function StudyMessage({ turn, go }: { turn: ChatTurn; go: (route: Route) => void }) {
  const { reply } = turn;
  if (!reply) {
    return (
      <View style={a.turn} accessibilityLiveRegion="polite">
        <UserMessage text={turn.question} voice={turn.voice} />
        <View style={a.replyLine}><Avatar /><View style={a.reply}><Text style={a.replySource}>Уруй готовит ответ…</Text></View></View>
      </View>
    );
  }
  const { action } = reply;
  const source = { gigachat: 'GigaChat', planner: 'Твой план', identity: 'Память чата', demo: 'Встроенная подсказка' }[reply.source];
  return (
    <Reveal style={a.turn}>
      <UserMessage text={turn.question} voice={turn.voice} />
      <View style={a.replyLine}>
        <Avatar />
        <View style={a.reply}>
          <Text style={a.replySource}>Уруй · {source}</Text>
          <Text selectable style={a.replyText}>{reply.text}</Text>
          {action && (
            <Pressable onPress={() => go(action.route)} accessibilityRole="button"
              style={({ pressed }) => [a.replyAction, pressed && s.pressed]}>
              <Text style={a.replyActionText}>{action.label}</Text>
              <ChevronRight size={17} color={c.brandDark} />
            </Pressable>
          )}
        </View>
      </View>
    </Reveal>
  );
}

export function Assistant({ compact, conversation, send, go, onRefresh, refreshEnabled, refreshing }: {
  compact: boolean; conversation: Conversation; send: (text: string, voice?: VoiceClip) => Promise<void>; go: (route: Route) => void;
  onRefresh: () => void; refreshEnabled: boolean; refreshing: boolean;
}) {
  const [draft, setDraft] = useState('');
  const mascot = useIllustrationEntrance();
  const scroller = useRef<ComponentRef<typeof ScrollView>>(null);
  const pending = conversation.some(turn => turn.reply === null);
  const voice = useVoiceRecorder((message, clip) => { void send(message, clip); });
  const canSend = voice.status === 'idle' && draft.trim().length > 0 && !pending;
  const empty = conversation.length === 0;
  useEffect(() => {
    if (!empty) scroller.current?.scrollToEnd({ animated: false });
  }, [conversation, empty]);

  function submit() {
    if (!canSend) return;
    const text = draft.trim();
    setDraft('');
    void send(text);
  }

  return (
    <KeyboardAvoidingView style={a.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <LinearGradient pointerEvents="none" colors={['#E5F0FF', '#F0F6FE', '#FAFCFF', '#FAFCFF']} locations={[0, 0.28, 0.58, 1]}
        style={StyleSheet.absoluteFill} />
      <RefreshScrollView scrollRef={scroller} refreshing={refreshing} refreshEnabled={refreshEnabled} onRefresh={onRefresh} style={a.scroll}
        contentContainerStyle={[a.transcript, empty && a.introTranscript, compact && a.compact]}
        keyboardShouldPersistTaps="handled" onContentSizeChange={() => { if (!empty) scroller.current?.scrollToEnd({ animated: false }); }}>
        {empty && <Reveal style={a.welcome}>
          <View style={a.scene}>
            <LinearGradient colors={['#DCEBFF', '#DCEAFB', '#F2F7FF']} style={a.welcomeCircle} />
            <Sparkles size={20} color="#BB6C23" style={a.sparkle} />
            <Sparkles size={12} color="#4979BB" style={a.sparkleSmall} />
            <View style={[a.tile, a.tileLeft]}><ArrivingIllustration kind="notebook" size={40} /></View>
            <View style={[a.tile, a.tileTop]}><ArrivingIllustration kind="book" size={41} /></View>
            <View style={[a.tile, a.tileRight]}><ArrivingIllustration kind="calendar" size={41} /></View>
            <Animated.Image source={foxWelcome} accessible={false} style={[a.welcomeArt, mascot]} resizeMode="contain" />
          </View>
          <Text accessibilityRole="header" style={a.welcomeTitle}>Привет! Чем помочь?</Text>
          <Text style={a.welcomeText}>Я Уруй. Помогу разобраться с уроками и посмотрю, что у тебя по плану.</Text>
        </Reveal>}
        {conversation.map(turn => <StudyMessage key={turn.id} turn={turn} go={go} />)}
      </RefreshScrollView>
      <View style={[a.composerSpace, compact && a.compact]}>
        {empty && voice.status === 'idle' && <ScrollView horizontal showsHorizontalScrollIndicator={false} keyboardShouldPersistTaps="handled" contentContainerStyle={a.prompts}>
          {prompts.map(({ title, art }, index) => (
            <MotionPressable key={title} accessibilityRole="button" onPress={() => void send(title)} style={a.prompt}>
              <View style={[a.hintIcon, { backgroundColor: hintColors[index] }]}><Illustration kind={art} size={25} /></View>
              <Text style={a.promptText}>{title}</Text>
            </MotionPressable>
          ))}
        </ScrollView>}
        <TourTarget name="chat-input" style={a.composer}>
          {voice.status === 'idle' && <TextInput value={draft} onChangeText={setDraft} maxLength={420} style={a.input}
            accessibilityLabel="Сообщение для Уруя" placeholder="Напиши свой вопрос…"
            placeholderTextColor={c.secondary} returnKeyType="send" onSubmitEditing={submit} />}
          {voice.error && <>
            <Text accessibilityLiveRegion="polite" style={a.voiceError}>{voice.error}</Text>
            {!!miniAppOrigin() && <MotionPressable accessibilityRole="button" onPress={openBotChat} style={a.voiceFallback}>
              <Text style={a.replyActionText}>Отправить голосовое в чат бота</Text>
            </MotionPressable>}
          </>}
          <View style={a.composerFoot}>
            <VoiceControls voice={voice} disabled={pending} />
            {voice.status === 'idle' && <MotionPressable accessibilityRole="button" accessibilityLabel="Отправить сообщение" onPress={submit} disabled={!canSend}
              style={[a.sendButton, !canSend && a.disabled]}>
              <ArrowUp color={c.surface} size={21} strokeWidth={2.5} />
            </MotionPressable>}
          </View>
        </TourTarget>
      </View>
    </KeyboardAvoidingView>
  );
}

const hintColors = ['#FAECD4', '#E8F1FF', '#E4EEFE', '#FBE9DC'];

const a = StyleSheet.create({
  screen: { flex: 1, backgroundColor: c.canvas },
  compact: { paddingHorizontal: 15 },
  avatar: { width: 40, height: 40, borderRadius: 16, backgroundColor: c.blueLight, alignItems: 'center', justifyContent: 'center', flexShrink: 0 },
  avatarArt: { width: 36, height: 36 },
  scroll: { flex: 1 },
  transcript: { paddingHorizontal: 30, paddingTop: 18, paddingBottom: 18, gap: 15, width: '100%', maxWidth: 870, alignSelf: 'center' },
  introTranscript: { flexGrow: 1, justifyContent: 'center', paddingTop: 4, paddingBottom: 22 },
  welcome: { alignItems: 'center', justifyContent: 'center', minHeight: 280, paddingHorizontal: 18 },
  scene: { width: 250, height: 188, alignItems: 'center', justifyContent: 'flex-end' },
  welcomeCircle: { position: 'absolute', inset: 12, borderRadius: 90, opacity: 0.74 },
  sparkle: { position: 'absolute', top: 51, right: 30 },
  sparkleSmall: { position: 'absolute', top: 20, left: 29 },
  tile: { position: 'absolute', width: 47, height: 44, borderRadius: 14, backgroundColor: '#FFFFFF',
    alignItems: 'center', justifyContent: 'center', boxShadow: '0 7px 18px rgba(31, 67, 126, 0.14)' },
  tileLeft: { top: 27, left: 31, transform: [{ rotate: '-15deg' }] },
  tileTop: { top: 6, left: 103, transform: [{ rotate: '6deg' }] },
  tileRight: { top: 34, right: 28, transform: [{ rotate: '12deg' }] },
  welcomeTitle: { maxWidth: 270, marginTop: 4, fontSize: 30, lineHeight: 36, letterSpacing: -1.05, fontWeight: '900', textAlign: 'center', color: c.ink },
  welcomeText: { marginTop: 9, maxWidth: 250, fontSize: 14, lineHeight: 21, textAlign: 'center', color: c.secondary },
  welcomeArt: { width: 151, height: 151, marginBottom: -2 },
  prompts: { flexDirection: 'row', gap: 7, paddingBottom: 10, paddingHorizontal: 1 },
  prompt: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingVertical: 5, paddingLeft: 6, paddingRight: 11, borderRadius: 17,
    backgroundColor: c.surface, borderColor: c.line, borderWidth: 1, minHeight: 43 },
  hintIcon: { width: 27, height: 27, borderRadius: 9, alignItems: 'center', justifyContent: 'center' },
  promptText: { fontSize: 12, fontWeight: '800', color: c.ink },
  turn: { gap: 10 },
  userBubble: { alignSelf: 'flex-end', maxWidth: '90%', backgroundColor: c.action, paddingHorizontal: 14, paddingVertical: 10,
    borderRadius: 20, borderBottomRightRadius: 6 },
  userText: { color: c.surface, fontSize: 15, lineHeight: 21 },
  transcriptText: { color: '#EEF5FF', fontSize: 13, lineHeight: 19, marginTop: 4 },
  voiceError: { color: '#8F2944', fontSize: 12, lineHeight: 16, paddingHorizontal: 8, paddingBottom: 4 },
  voiceFallback: { paddingHorizontal: 8, minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' },
  replyLine: { flexDirection: 'row', alignItems: 'flex-start', gap: 8 },
  reply: { maxWidth: '84%', alignSelf: 'flex-start', gap: 7, borderWidth: 1, borderColor: c.line, minWidth: 108,
    borderRadius: 20, borderTopLeftRadius: 6, backgroundColor: c.surface, paddingVertical: 11, paddingHorizontal: 13 },
  replySource: { color: c.brandDark, fontSize: 11, fontWeight: '800' },
  replyText: { color: c.ink, fontSize: 15, lineHeight: 22 },
  replyAction: { paddingVertical: 5, minHeight: 32, flexDirection: 'row', gap: 4, alignItems: 'center', alignSelf: 'flex-start' },
  replyActionText: { color: c.brandDark, fontSize: 13, fontWeight: '800', flexShrink: 1 },
  composerSpace: { paddingHorizontal: 30, paddingTop: 4, paddingBottom: 10, alignSelf: 'center', width: '100%', maxWidth: 870 },
  composer: { backgroundColor: c.surface, borderColor: '#93B6E8', borderWidth: 1, borderRadius: 24, padding: 6,
    boxShadow: '0 7px 18px rgba(31, 67, 126, 0.11)' },
  input: { minHeight: 39, paddingHorizontal: 11, fontSize: 15, color: c.ink },
  composerFoot: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', minHeight: 44 },
  sendButton: { width: 44, height: 44, borderRadius: 22, backgroundColor: c.ink, justifyContent: 'center', alignItems: 'center' },
  disabled: { opacity: 0.45 },
});
