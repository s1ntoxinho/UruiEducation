import { RecordingPresets, requestRecordingPermissionsAsync, setAudioModeAsync, useAudioPlayer, useAudioPlayerStatus, useAudioRecorder, useAudioRecorderState } from 'expo-audio';
import { File } from 'expo-file-system';
import { Mic, Pause, Play, Square, Trash2 } from 'lucide-react-native';
import { useEffect, useRef, useState } from 'react';
import { Platform, StyleSheet, View } from 'react-native';
import { miniAppHeaders, miniAppOrigin } from './telegramMiniApp';
import { MotionPressable } from './motion';
import { Text } from './Typography';
import { palette as c } from './theme';
import { startWebVoice } from './webVoice';

export type VoiceClip = { uri: string; duration: number };
const durationLimit = 119;
const maxBytes = 8 * 1024 * 1024;
const webMime = typeof MediaRecorder === 'undefined' ? undefined
  : ['audio/ogg;codecs=opus', 'audio/webm;codecs=opus', 'audio/mp4', 'audio/webm']
    .find(type => MediaRecorder.isTypeSupported(type));
const recordingOptions = {
  ...RecordingPresets.HIGH_QUALITY,
  numberOfChannels: 1,
  bitRate: 64000,
  web: { ...RecordingPresets.HIGH_QUALITY.web, mimeType: webMime, bitsPerSecond: 64000 },
};
type VoiceStatus = 'idle' | 'starting' | 'recording' | 'stopping' | 'ready' | 'sending';

export function releaseVoice(uri: string) {
  if (Platform.OS === 'web') URL.revokeObjectURL(uri);
  else {
    try { new File(uri).delete(); } catch { /* Cached recordings can already be gone. */ }
  }
}

export function useVoiceRecorder(deliver: (text: string, clip: VoiceClip) => void) {
  const recorder = useAudioRecorder(recordingOptions);
  const { durationMillis } = useAudioRecorderState(recorder, 250);
  const [status, setStatus] = useState<VoiceStatus>('idle');
  const [clip, setClip] = useState<VoiceClip | null>(null);
  const [error, setError] = useState('');
  const [webSeconds, setWebSeconds] = useState(0);
  const webRecording = useRef<Awaited<ReturnType<typeof startWebVoice>> | null>(null);
  const stage = useRef<VoiceStatus>('idle');
  const ownedUri = useRef<string | null>(null);
  const mounted = useRef(true);
  const startedAt = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const upload = useRef<AbortController | null>(null);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (timer.current) clearTimeout(timer.current);
      upload.current?.abort();
      webRecording.current?.close();
      if (ownedUri.current) releaseVoice(ownedUri.current);
      // The web recorder releases the microphone when it receives the stop event.
      if (Platform.OS === 'web' && stage.current === 'recording' && recorder.isRecording) {
        void recorder.stop().then(() => { if (recorder.uri) releaseVoice(recorder.uri); }).catch(() => {});
      }
      if (stage.current === 'recording' || stage.current === 'starting') {
        void setAudioModeAsync({ allowsRecording: false }).catch(() => {});
      }
    };
  }, [recorder]);

  useEffect(() => {
    if (status !== 'recording' || !webRecording.current) return;
    const clock = setInterval(() => setWebSeconds((Date.now() - startedAt.current) / 1000), 250);
    return () => clearInterval(clock);
  }, [status]);

  function transition(next: VoiceStatus) {
    stage.current = next;
    if (mounted.current) setStatus(next);
  }

  async function start() {
    if (stage.current !== 'idle') return;
    transition('starting');
    setError('');
    try {
      if (Platform.OS === 'web') {
        if (miniAppOrigin() && typeof AudioContext !== 'undefined' && typeof navigator.mediaDevices?.getUserMedia === 'function') {
          const recording = await startWebVoice().catch((failure: unknown) => {
            if (typeof MediaRecorder === 'undefined' || (failure instanceof Error && failure.name === 'NotAllowedError')) {
              throw failure;
            }
            return null;
          });
          if (recording) {
            if (!mounted.current) {
              recording.close();
              return;
            }
            webRecording.current = recording;
            setWebSeconds(0);
            startedAt.current = Date.now();
            transition('recording');
            timer.current = setTimeout(() => { void stop(); }, durationLimit * 1000);
            return;
          }
        }
        if (!globalThis.navigator?.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
          setError(miniAppOrigin()
            ? 'Этот браузер внутри Telegram не предоставляет микрофон.'
            : 'Запись доступна в браузере с поддержкой микрофона на HTTPS или localhost.');
          transition('idle');
          return;
        }
      } else {
        const permission = await requestRecordingPermissionsAsync();
        if (!mounted.current) return;
        if (!permission.granted) {
          setError('Разрешите доступ к микрофону в настройках устройства.');
          transition('idle');
          return;
        }
        await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
        if (!mounted.current) {
          void setAudioModeAsync({ allowsRecording: false }).catch(() => {});
          return;
        }
      }
      await recorder.prepareToRecordAsync();
      if (!mounted.current) {
        if (Platform.OS === 'web') {
          recorder.record();
          await recorder.stop();
          if (recorder.uri) releaseVoice(recorder.uri);
        }
        return;
      }
      recorder.record();
      startedAt.current = Date.now();
      transition('recording');
      timer.current = setTimeout(() => { void stop(); }, durationLimit * 1000);
    } catch (failure) {
      if (!mounted.current) return;
      void setAudioModeAsync({ allowsRecording: false }).catch(() => {});
      const denied = failure instanceof Error && failure.name === 'NotAllowedError';
      setError(denied ? 'Доступ к микрофону запрещён. Проверьте разрешение для Telegram или браузера.'
        : 'Не удалось запустить микрофон. Попробуйте ещё раз.');
      transition('idle');
    }
  }

  async function stop(discard = false) {
    if (stage.current !== 'recording') return;
    transition('stopping');
    if (timer.current) clearTimeout(timer.current);
    const duration = (Date.now() - startedAt.current) / 1000;
    const capture = webRecording.current;
    webRecording.current = null;
    try {
      let uri: string | null;
      if (capture) {
        const blob = await capture.finish(discard || duration < 0.3);
        uri = blob ? URL.createObjectURL(blob) : null;
      } else {
        await recorder.stop();
        uri = recorder.uri;
      }
      if (uri && (!mounted.current || discard || duration < 0.3)) releaseVoice(uri);
      if (!mounted.current) return;
      if (uri && !discard && duration >= 0.3) {
        ownedUri.current = uri;
        setClip({ uri, duration });
        transition('ready');
        return;
      }
      if (!discard) setError('Запись слишком короткая. Попробуйте ещё раз.');
    } catch (failure) {
      if (mounted.current) setError(capture && failure instanceof Error ? failure.message : 'Не удалось сохранить запись.');
    } finally {
      void setAudioModeAsync({ allowsRecording: false }).catch(() => {});
    }
    transition('idle');
  }

  function remove() {
    if (stage.current !== 'ready') return;
    if (ownedUri.current) releaseVoice(ownedUri.current);
    ownedUri.current = null;
    setClip(null);
    setError('');
    transition('idle');
  }

  async function send() {
    if (!clip || stage.current !== 'ready') return;
    transition('sending');
    setError('');
    const controller = new AbortController();
    upload.current = controller;
    const timeout = setTimeout(() => controller.abort(), 70000);
    try {
      const text = await transcribeVoice(clip.uri, controller.signal);
      if (!mounted.current) return;
      ownedUri.current = null;
      setClip(null);
      deliver(text, clip);
      transition('idle');
    } catch (failure) {
      if (!mounted.current) return;
      setError(controller.signal.aborted ? 'Распознавание заняло слишком долго. Попробуйте отправить ещё раз.'
        : failure instanceof Error ? failure.message : 'Запись не отправилась. Попробуйте ещё раз.');
      transition('ready');
    } finally {
      clearTimeout(timeout);
      upload.current = null;
    }
  }

  return { status, seconds: webRecording.current ? webSeconds : durationMillis / 1000, clip, error, start, stop, remove, send };
}

async function transcribeVoice(uri: string, signal: AbortSignal) {
  const origin = miniAppOrigin();
  const base = origin || process.env.EXPO_PUBLIC_STUDY_CHAT_URL || (Platform.OS === 'web' ? 'http://127.0.0.1:8765' : '');
  if (!base) throw new Error('Для голосовых нужен адрес сервера Уруя.');
  const telegram = miniAppHeaders();
  if (origin && !telegram['X-Telegram-Init-Data']) {
    throw new Error('Откройте Уруй через меню бота в Telegram, чтобы отправить запись.');
  }
  const blob = Platform.OS === 'web' ? await (await fetch(uri, { signal })).blob() : new File(uri);
  if (!blob.size || blob.size > maxBytes) throw new Error('Запишите голосовое покороче.');
  const response = await fetch(new URL('/api/voice', base).toString(), {
    method: 'POST', signal,
    headers: { 'Content-Type': blob.type || 'application/octet-stream', ...telegram },
    body: Platform.OS === 'web' ? blob : await blob.arrayBuffer(),
  }).catch(() => { throw new Error('Не удалось связаться с сервером Уруя.'); });
  const result = await response.json().catch(() => ({}));
  if (response.ok && typeof result.text === 'string' && result.text.trim()) return result.text.trim();
  if (result.error === 'telegram_login_required' || result.error === 'telegram_registration_required') {
    throw new Error('Откройте приложение из чата Уруя в Telegram после регистрации.');
  }
  if (result.error === 'speech_not_configured') throw new Error('На сервере Уруя не настроено распознавание речи.');
  if (result.error === 'audio_converter_unavailable') throw new Error('Сервер Уруя сейчас не может преобразовать запись.');
  if (result.error === 'speech_rate_limited') throw new Error('Лимит распознавания исчерпан. Попробуйте отправить запись позже.');
  if (result.error === 'no_speech') throw new Error('Речь не удалось разобрать. Запишите ещё раз или напишите вопрос.');
  if (response.status === 413) throw new Error('Запишите голосовое до двух минут.');
  if (response.status === 415 || response.status === 422) throw new Error('Не удалось прочитать запись. Попробуйте записать снова.');
  throw new Error('Распознавание сейчас недоступно. Запись можно отправить повторно.');
}

function durationLabel(seconds: number) {
  const count = Math.floor(seconds);
  return `${Math.floor(count / 60)}:${String(count % 60).padStart(2, '0')}`;
}

export function VoicePlayback({ clip, inverse = false }: { clip: VoiceClip; inverse?: boolean }) {
  const player = useAudioPlayer(clip.uri, { updateInterval: 150 });
  const status = useAudioPlayerStatus(player);
  const color = inverse ? c.surface : c.brandDark;
  const Icon = status.playing ? Pause : Play;
  const progress = Math.min(1, status.currentTime / clip.duration);
  function toggle() {
    if (status.playing) player.pause();
    else {
      if (status.didJustFinish || progress >= 0.98) void player.seekTo(0).then(() => player.play()).catch(() => {});
      else player.play();
    }
  }
  return (
    <View style={v.playback}>
      <MotionPressable accessibilityRole="button" accessibilityLabel={status.playing ? 'Пауза' : 'Прослушать запись'}
        onPress={toggle} style={[v.control, inverse && v.inverseControl]}><Icon size={17} color={color} /></MotionPressable>
      <View style={v.wave} accessible={false}>
        {wave.map((height, index) => <View key={index} style={{ height, width: 3, borderRadius: 2,
          backgroundColor: (index + 1) / wave.length <= progress ? color : inverse ? '#91B4E8' : '#8CB1E8' }} />)}
      </View>
      <Text style={[v.time, { color }]}>{durationLabel(clip.duration)}</Text>
    </View>
  );
}

export function VoiceControls({ voice, disabled }: { voice: ReturnType<typeof useVoiceRecorder>; disabled: boolean }) {
  const { status, clip } = voice;
  if (status === 'recording') return (
    <View style={v.bar}>
      <MotionPressable accessibilityRole="button" accessibilityLabel="Отменить запись" onPress={() => void voice.stop(true)} style={v.control}>
        <Trash2 size={19} color={c.brandDark} />
      </MotionPressable>
      <View style={v.recording}><View style={v.redDot} /><Text style={v.time}>Запись {durationLabel(voice.seconds)}</Text></View>
      <MotionPressable accessibilityRole="button" accessibilityLabel="Остановить запись" onPress={() => void voice.stop()} style={v.recordButton}>
        <Square size={16} fill={c.surface} color={c.surface} />
      </MotionPressable>
    </View>
  );
  if ((status === 'ready' || status === 'sending') && clip) return (
    <View style={v.bar}>
      <MotionPressable accessibilityRole="button" accessibilityLabel="Удалить запись" disabled={status === 'sending'} onPress={voice.remove} style={v.control}>
        <Trash2 size={19} color={c.brandDark} />
      </MotionPressable>
      <VoicePlayback clip={clip} />
      <MotionPressable accessibilityRole="button" accessibilityLabel="Отправить голосовое" onPress={() => void voice.send()}
        disabled={disabled || status === 'sending'} style={[v.submit, status === 'sending' && v.busy]}>
        <Text style={v.submitText}>{status === 'sending' ? 'Отправка…' : 'Отправить'}</Text>
      </MotionPressable>
    </View>
  );
  if (status !== 'idle') return <Text accessibilityLiveRegion="polite" style={v.time}>{status === 'starting' ? 'Включаем микрофон…' : 'Сохраняем запись…'}</Text>;
  return <MotionPressable accessibilityRole="button" accessibilityLabel="Записать голосовое" disabled={disabled}
    onPress={() => void voice.start()} style={[v.control, disabled && v.busy]}><Mic size={21} color={c.brandDark} /></MotionPressable>;
}

const wave = [8, 15, 10, 21, 15, 24, 12, 19, 10, 6];
const v = StyleSheet.create({
  bar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 4, width: '100%' },
  control: { width: 44, height: 44, borderRadius: 22, backgroundColor: c.blueLight, alignItems: 'center', justifyContent: 'center', flexShrink: 0 },
  recordButton: { width: 44, height: 44, borderRadius: 22, backgroundColor: '#AE3453', alignItems: 'center', justifyContent: 'center' },
  inverseControl: { backgroundColor: '#3A629F' },
  recording: { flexDirection: 'row', alignItems: 'center', gap: 7 },
  redDot: { width: 8, height: 8, borderRadius: 4, backgroundColor: '#AE3453' },
  playback: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  wave: { flexDirection: 'row', alignItems: 'center', gap: 2, height: 25 },
  time: { color: c.brandDark, fontSize: 12, fontWeight: '800' },
  submit: { minHeight: 44, paddingHorizontal: 9, borderRadius: 16, backgroundColor: c.action, alignItems: 'center', justifyContent: 'center' },
  submitText: { color: c.surface, fontSize: 12, fontWeight: '800' },
  busy: { opacity: 0.55 },
});
