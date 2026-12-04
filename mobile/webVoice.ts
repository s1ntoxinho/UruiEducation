const sampleRate = 16000;

const worklet = `
class UruiVoiceRecorder extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buffer = new Float32Array(2048);
    this.used = 0;
    this.port.onmessage = () => {
      this.flush();
      this.port.postMessage(null);
    };
  }
  flush() {
    if (this.used) this.port.postMessage(this.buffer.slice(0, this.used));
    this.used = 0;
  }
  process(inputs) {
    const channel = inputs[0][0];
    if (channel) {
      for (const sample of channel) {
        this.buffer[this.used++] = sample;
        if (this.used === this.buffer.length) this.flush();
      }
    }
    return true;
  }
}
registerProcessor('urui-voice-recorder', UruiVoiceRecorder);
`;

export function voiceWav(chunks: Float32Array[], inputRate: number): Blob {
  const sampleCount = chunks.reduce((count, chunk) => count + chunk.length, 0);
  const source = new Float32Array(sampleCount);
  let position = 0;
  let peak = 0;
  for (const chunk of chunks) {
    source.set(chunk, position);
    position += chunk.length;
    for (const sample of chunk) peak = Math.max(peak, Math.abs(sample));
  }
  if (!sampleCount || peak < 0.0002) {
    throw new Error('Микрофон не записал звук. Проверьте выбранный микрофон и запишите ещё раз.');
  }

  const ratio = inputRate / sampleRate;
  const outputSamples = Math.floor(sampleCount / ratio);
  const buffer = new ArrayBuffer(44 + outputSamples * 2);
  const view = new DataView(buffer);
  const label = (offset: number, value: string) => {
    for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i));
  };
  label(0, 'RIFF');
  view.setUint32(4, buffer.byteLength - 8, true);
  label(8, 'WAVEfmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  label(36, 'data');
  view.setUint32(40, outputSamples * 2, true);

  const gain = Math.max(1, Math.min(8, 0.65 / peak));
  for (let i = 0; i < outputSamples; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.max(start + 1, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let sample = start; sample < end; sample++) sum += source[sample];
    const value = Math.max(-1, Math.min(1, gain * sum / (end - start)));
    view.setInt16(44 + i * 2, Math.round(value * 32767), true);
  }
  return new Blob([buffer], { type: 'audio/wav' });
}

export async function startWebVoice() {
  const context = new AudioContext();
  const resume = context.resume();
  void resume.catch(() => undefined);
  let stream: MediaStream | undefined;
  let processor: AudioNode | undefined;
  let source: MediaStreamAudioSourceNode | undefined;
  let flush: (() => Promise<void>) | undefined;
  const chunks: Float32Array[] = [];

  function close() {
    source?.disconnect();
    processor?.disconnect();
    stream?.getTracks().forEach(track => track.stop());
    void context.close().catch(() => undefined);
  }

  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    let startupTimeout: ReturnType<typeof setTimeout> | undefined;
    try {
      await Promise.race([resume, new Promise<never>((_, reject) => {
        startupTimeout = setTimeout(() => reject(new Error('Web Audio did not start')), 3000);
      })]);
    } finally {
      clearTimeout(startupTimeout);
    }
    source = context.createMediaStreamSource(stream);
    if (context.audioWorklet && typeof AudioWorkletNode !== 'undefined') {
      const module = URL.createObjectURL(new Blob([worklet], { type: 'application/javascript' }));
      try {
        await context.audioWorklet.addModule(module);
        const node = new AudioWorkletNode(context, 'urui-voice-recorder');
        let drained: (() => void) | undefined;
        node.port.onmessage = ({ data }: MessageEvent<Float32Array | null>) => {
          if (data) chunks.push(data);
          else drained?.();
        };
        flush = () => new Promise<void>(resolve => {
          const timeout = setTimeout(resolve, 250);
          drained = () => { clearTimeout(timeout); resolve(); };
          node.port.postMessage('flush');
        });
        processor = node;
      } catch {
        // Some embedded browsers cannot load a worklet from a blob URL.
      } finally {
        URL.revokeObjectURL(module);
      }
    }
    if (!processor) {
      const node = context.createScriptProcessor(2048, 1, 1);
      node.onaudioprocess = ({ inputBuffer }) => chunks.push(inputBuffer.getChannelData(0).slice());
      processor = node;
    }
    source.connect(processor);
    processor.connect(context.destination);
  } catch (error) {
    close();
    throw error;
  }

  return {
    close,
    async finish(discard: boolean) {
      try {
        if (discard) return null;
        await flush?.();
        return voiceWav(chunks, context.sampleRate);
      } finally {
        close();
      }
    },
  };
}
