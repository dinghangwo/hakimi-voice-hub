const path = require("path");
const os = require("os");
const fs = require("fs");
const readline = require("readline");

const nm = path.join(os.homedir(), ".dsh", "profiles", "desktop", "node_modules");
const sherpa = require(path.join(nm, "sherpa-onnx-node"));
const modelDir = path.join(os.homedir(), ".dsh", "speech-to-text", "sensevoice", "models", "sensevoice-onnx");
const speakerModelPath = path.join(__dirname, "models", "3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx");

const recognizer = new sherpa.OfflineRecognizer({
  featConfig: { sampleRate: 16000, featureDim: 80 },
  modelConfig: {
    senseVoice: {
      model: path.join(modelDir, "model.int8.onnx"),
      language: "zh",
      useInverseTextNormalization: 1,
    },
    tokens: path.join(modelDir, "tokens.txt"),
    numThreads: Math.min(6, Math.max(2, os.cpus().length >> 1)),
    provider: "cpu",
    debug: 0,
  },
});

let speakerExtractor = null;
let speakerDim = 0;
if (fs.existsSync(speakerModelPath)) {
  try {
    speakerExtractor = new sherpa.SpeakerEmbeddingExtractor({
      model: speakerModelPath,
      numThreads: 2,
      provider: "cpu",
      debug: 0,
    });
    speakerDim = speakerExtractor.dim || 0;
  } catch (e) {
    speakerExtractor = null;
    speakerDim = 0;
  }
}

function loadPcmSamples(filePath) {
  const buf = fs.readFileSync(filePath);
  const count = Math.floor(buf.length / 2);
  const samples = new Float32Array(count);
  let sum = 0;
  for (let i = 0; i < count; i++) sum += buf.readInt16LE(i * 2);
  const mean = count > 0 ? sum / count : 0;
  let peak = 0;
  for (let i = 0; i < count; i++) {
    const v = buf.readInt16LE(i * 2) - mean;
    const av = Math.abs(v);
    if (av > peak) peak = av;
    samples[i] = v / 32768.0;
  }
  if (peak > 80) {
    const gain = Math.min(10.0, (0.85 * 32768.0) / peak);
    for (let i = 0; i < count; i++) {
      let s = samples[i] * gain;
      if (s > 1) s = 1;
      else if (s < -1) s = -1;
      samples[i] = s;
    }
  }
  return samples;
}

function extractActiveSpeech(samples) {
  // Keep 20ms (320-sample) frames with speech energy so silence doesn't dilute voiceprint
  const frameLen = 320;
  const numFrames = Math.floor(samples.length / frameLen);
  if (numFrames < 10) return { speech: samples, speechSec: samples.length / 16000.0 };

  const rmsList = new Float32Array(numFrames);
  let maxRms = 0;
  for (let f = 0; f < numFrames; f++) {
    let sq = 0;
    const base = f * frameLen;
    for (let i = 0; i < frameLen; i++) {
      const s = samples[base + i];
      sq += s * s;
    }
    const r = Math.sqrt(sq / frameLen);
    rmsList[f] = r;
    if (r > maxRms) maxRms = r;
  }
  const thresh = Math.max(0.015, maxRms * 0.14);
  const keep = new Uint8Array(numFrames);
  for (let f = 0; f < numFrames; f++) {
    if (rmsList[f] >= thresh) {
      // Include 1-frame hangover on both sides
      if (f > 0) keep[f - 1] = 1;
      keep[f] = 1;
      if (f + 1 < numFrames) keep[f + 1] = 1;
    }
  }
  let keptFrames = 0;
  for (let f = 0; f < numFrames; f++) if (keep[f]) keptFrames++;
  if (keptFrames < 18) {
    // < 0.36s kept -> fall back to full waveform
    return { speech: samples, speechSec: keptFrames * 0.02 };
  }
  const speech = new Float32Array(keptFrames * frameLen);
  let offset = 0;
  for (let f = 0; f < numFrames; f++) {
    if (keep[f]) {
      speech.set(samples.subarray(f * frameLen, (f + 1) * frameLen), offset);
      offset += frameLen;
    }
  }
  return { speech, speechSec: keptFrames * 0.02 };
}

function computeNormalizedEmbedding(samples) {
  if (!speakerExtractor) return { embedding: null, speechSec: 0 };
  const { speech, speechSec } = extractActiveSpeech(samples);
  // Cap CAM++ waveform to 16s of active speech so 1-5 min monologues stay fast & accurate
  const maxSpSamples = 16 * 16000;
  let camInput = speech;
  if (speech.length > maxSpSamples) {
    const half = 8 * 16000;
    camInput = new Float32Array(maxSpSamples);
    camInput.set(speech.subarray(0, half), 0);
    const tailStart = Math.max(half, speech.length - half);
    camInput.set(speech.subarray(tailStart, tailStart + half), half);
  }
  const stream = speakerExtractor.createStream();
  stream.acceptWaveform({ sampleRate: 16000, samples: camInput });
  stream.inputFinished();
  if (!speakerExtractor.isReady(stream)) {
    return { embedding: null, speechSec };
  }
  const raw = speakerExtractor.compute(stream);
  let normSq = 0;
  for (let i = 0; i < raw.length; i++) normSq += raw[i] * raw[i];
  const norm = Math.sqrt(normSq);
  if (!(norm > 1e-8)) return { embedding: null, speechSec };
  const vec = new Array(raw.length);
  for (let i = 0; i < raw.length; i++) vec[i] = Number((raw[i] / norm).toFixed(6));
  return { embedding: vec, speechSec: Number(speechSec.toFixed(2)) };
}

function decodeSamplesChunked(samples) {
  // SenseVoice OfflineRecognizer works best on <=25s segments; split long monologues at low-energy pauses
  const sr = 16000;
  const maxSingle = 24 * sr;
  if (samples.length <= maxSingle) {
    const stream = recognizer.createStream();
    stream.acceptWaveform({ sampleRate: sr, samples });
    recognizer.decode(stream);
    const res = recognizer.getResult(stream);
    return (res && res.text ? res.text : "").trim();
  }

  const parts = [];
  const win = 1600; // 100ms window for pause boundary search
  const minSeg = 15 * sr;
  const maxSeg = 24 * sr;
  let pos = 0;
  while (pos < samples.length) {
    const remain = samples.length - pos;
    let end = samples.length;
    if (remain > maxSeg) {
      const searchStart = pos + minSeg;
      const searchEnd = Math.min(samples.length - win, pos + maxSeg);
      let bestCut = pos + 21 * sr;
      let bestEnergy = Infinity;
      for (let c = searchStart; c <= searchEnd; c += win) {
        let sq = 0;
        for (let i = 0; i < win; i++) {
          const v = samples[c + i];
          sq += v * v;
        }
        if (sq < bestEnergy) {
          bestEnergy = sq;
          bestCut = c + (win >> 1);
        }
      }
      end = bestCut;
    }
    const seg = samples.subarray(pos, end);
    if (seg.length >= 1600) {
      const stream = recognizer.createStream();
      stream.acceptWaveform({ sampleRate: sr, samples: seg });
      recognizer.decode(stream);
      const res = recognizer.getResult(stream);
      const t = (res && res.text ? res.text : "").trim();
      if (t) parts.push(t);
    }
    pos = end;
  }
  return parts.join("");
}

process.stdout.write(
  JSON.stringify({
    ready: true,
    speakerReady: Boolean(speakerExtractor),
    speakerDim,
  }) + "\n"
);

const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });

rl.on("line", (line) => {
  const trimmed = line.trim();
  if (!trimmed) return;
  try {
    const req = JSON.parse(trimmed);
    if (req.action === "quit") {
      process.exit(0);
    }
    if (req.action === "decode_pcm_file" && req.path) {
      const t0 = Date.now();
      const samples = loadPcmSamples(req.path);
      const text = decodeSamplesChunked(samples);
      let embedding = null;
      let speechSec = Number((samples.length / 16000.0).toFixed(2));
      if (req.extract_embedding && speakerExtractor) {
        const sp = computeNormalizedEmbedding(samples);
        embedding = sp.embedding;
        if (sp.speechSec > 0) speechSec = sp.speechSec;
      }
      process.stdout.write(
        JSON.stringify({
          ok: true,
          text,
          embedding,
          speechSec,
          ms: Date.now() - t0,
        }) + "\n"
      );
      return;
    }
    if (req.action === "extract_embedding_file" && req.path) {
      const t0 = Date.now();
      if (!speakerExtractor) {
        process.stdout.write(JSON.stringify({ ok: false, error: "speaker_model_unavailable" }) + "\n");
        return;
      }
      const samples = loadPcmSamples(req.path);
      const sp = computeNormalizedEmbedding(samples);
      process.stdout.write(
        JSON.stringify({
          ok: Boolean(sp.embedding),
          embedding: sp.embedding,
          speechSec: sp.speechSec,
          ms: Date.now() - t0,
        }) + "\n"
      );
      return;
    }
    process.stdout.write(JSON.stringify({ ok: false, error: "unknown_action" }) + "\n");
  } catch (e) {
    process.stdout.write(JSON.stringify({ ok: false, error: String(e && e.message ? e.message : e) }) + "\n");
  }
});
