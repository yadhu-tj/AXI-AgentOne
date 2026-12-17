export const SAMPLE_RATE = 16000;
export const MAX_RECORD_MS = 11000;

export function encodeWav(samples, inputRate) {
  const size = Math.floor(samples.length * SAMPLE_RATE / inputRate);
  const bytes = new ArrayBuffer(44 + size * 2);
  const view = new DataView(bytes);
  for (const [offset, text] of [[0, "RIFF"], [8, "WAVEfmt "], [36, "data"]]) {
    for (let i = 0; i < text.length; i++) view.setUint8(offset + i, text.charCodeAt(i));
  }
  for (const [offset, value] of [[4, bytes.byteLength - 8], [16, 16], [24, SAMPLE_RATE], [28, SAMPLE_RATE * 2], [40, size * 2]]) {
    view.setUint32(offset, value, true);
  }
  for (const [offset, value] of [[20, 1], [22, 1], [32, 2], [34, 16]]) view.setUint16(offset, value, true);
  const step = inputRate / SAMPLE_RATE;
  for (let index = 0; index < size; index++) {
    const start = Math.floor(index * step);
    const stop = Math.min(samples.length, Math.max(start + 1, Math.floor((index + 1) * step)));
    let sum = 0;
    for (let sample = start; sample < stop; sample++) sum += samples[sample];
    const value = Math.max(-1, Math.min(1, sum / (stop - start)));
    view.setInt16(44 + index * 2, Math.round(value * (value < 0 ? 32768 : 32767)), true);
  }
  return new Blob([bytes], { type: "audio/wav" });
}

export function openRecorder(stream, onFrame, onLevel) {
  const context = new AudioContext();
  const source = context.createMediaStreamSource(stream);
  let processor;
  let stopped = false;
  const chunks = [];
  const loaded = context.audioWorklet.addModule(new URL("./microphone-worklet.js", import.meta.url));
  const ready = Promise.all([loaded, context.resume()]).then(() => {
    if (stopped) return;
    processor = new AudioWorkletNode(context, "microphone-capture", { channelCount: 1, channelCountMode: "explicit" });
    processor.port.onmessage = ({ data }) => {
      if (onLevel) {
        let power = 0;
        for (let i = 0; i < data.length; i++) power += data[i] * data[i];
        onLevel(Math.sqrt(power / data.length));
      }
      if (onFrame) onFrame(data, context.sampleRate);
      else chunks.push(data);
    };
    source.connect(processor);
    // The worklet outputs silence. Connecting it keeps the capture graph running.
    processor.connect(context.destination);
  });
  return {
    ready,
    stop() {
      stopped = true;
      source.disconnect();
      processor?.port.close();
      processor?.disconnect();
      stream.getTracks().forEach((track) => track.stop());
      void context.close().catch(() => {});
      return encodeChunks(chunks, context.sampleRate);
    },
  };
}

function encodeChunks(chunks, rate) {
  const samples = new Float32Array(chunks.reduce((total, chunk) => total + chunk.length, 0));
  let offset = 0;
  for (const chunk of chunks) {
    samples.set(chunk, offset);
    offset += chunk.length;
  }
  return encodeWav(samples, rate);
}

export function voiceTurns(onTurn, onLevel = () => {}) {
  let frames = [];
  let recent = [];
  let recentSamples = 0;
  let captureRate;
  let noise = 0.0005;
  let voiced = 0;
  let silence = 0;
  let duration = 0;
  function reset() {
    recent = [];
    recentSamples = 0;
    frames = [];
    voiced = silence = duration = 0;
  }
  function emit(chunks) {
    const audio = encodeChunks(chunks, captureRate);
    reset();
    onTurn(audio);
  }
  function feed(samples, rate) {
    captureRate = rate;
    recent.push(samples);
    recentSamples += samples.length;
    while (recentSamples > rate * 10.5) recentSamples -= recent.shift().length;
    let power = 0;
    for (const sample of samples) power += sample * sample;
    const level = Math.sqrt(power / samples.length);
    onLevel(level);
    const speaking = level >= Math.max(0.0015, noise * 3);
    if (!speaking && !voiced) noise = noise * 0.97 + level * 0.03;
    const ms = 1000 * samples.length / rate;
    if (!voiced && !speaking) {
      // Keep a little audio before speech so quiet initial consonants survive.
      frames = [...frames.slice(-Math.ceil(220 / ms) + 1), samples];
      return;
    }
    frames.push(samples);
    duration += ms;
    voiced += speaking ? ms : 0;
    silence = speaking ? 0 : silence + ms;
    if (silence < 550 && duration < 10500) return;
    if (voiced >= 75) { emit(frames); return; }
    frames = [];
    voiced = silence = duration = 0;
  }
  return { feed, reset, flush() {
    if (!recent.length || !recent.some((frame) => frame.some((sample) => Math.abs(sample) >= 0.0003))) return false;
    emit(recent);
    return true;
  } };
}
