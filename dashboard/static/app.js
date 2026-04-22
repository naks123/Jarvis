const $ = (id) => document.getElementById(id);

const statusText = $("status-text");
const stateText = $("state-text");
const stateSubtext = $("state-subtext");
const heardText = $("heard-text");
const replyText = $("reply-text");
const actionFeed = $("action-feed");
const hintText = $("hint-text");
const orbStage = $("orb-stage");
const orbCanvas = $("orb-canvas");
const canvasContext = orbCanvas.getContext("2d");

const desktopApi = window.jarvisDesktop || null;
const speechAudio = new Audio();
speechAudio.preload = "auto";

const modeCopy = {
  idle: {
    label: "Idle",
    subtext: "Click to talk.",
    hint: "Click the orb and speak naturally.",
  },
  listening: {
    label: "Listening",
    subtext: "I am listening.",
    hint: "Pause briefly or click again when you are done.",
  },
  transcribing: {
    label: "Transcribing",
    subtext: "Capturing your request.",
    hint: "Keep speaking. I will wait for a pause.",
  },
  thinking: {
    label: "Thinking",
    subtext: "Understanding what to do.",
    hint: "Working on your request.",
  },
  acting: {
    label: "Acting",
    subtext: "Taking action.",
    hint: "Working through it.",
  },
  speaking: {
    label: "Speaking",
    subtext: "Responding aloud.",
    hint: "Click the orb to interrupt.",
  },
};

const appState = {
  mode: "idle",
  micReady: false,
  recognitionActive: false,
  recordingActive: false,
  processing: false,
  speaking: false,
  pendingListenStart: false,
  finalTranscript: "",
  silenceTimer: null,
  recordingMonitorId: 0,
  recordingStartedAt: 0,
  speechDetectedInRecording: false,
  recordingChunks: [],
  manualStopRequested: false,
  lastSpeechAt: 0,
  speechFinishNotified: true,
  speechWaiters: [],
  currentSpeechUrl: "",
  recognition: null,
  mediaRecorder: null,
  audioContext: null,
  micStream: null,
  micAnalyser: null,
  outputSourceNode: null,
  outputAnalyser: null,
  voice: {
    provider: "system",
    enabled: true,
    defaultSpokenResponses: true,
  },
  speechInput: {
    provider: "browser",
    silenceMs: 2200,
    maxRecordingMs: 15000,
  },
};

function truncate(text, maxLength = 140) {
  if (!text) return "";
  return text.length > maxLength ? `${text.slice(0, maxLength - 1)}…` : text;
}

function setStatus(text) {
  statusText.textContent = text;
}

function idleStatus() {
  let speechLabel = "Browser listening";
  if (appState.speechInput.provider === "openai") {
    speechLabel = "OpenAI listening";
  } else if (appState.speechInput.provider === "faster-whisper" || appState.speechInput.provider === "local") {
    speechLabel = "Local listening";
  }
  const voiceLabel = appState.voice.provider === "elevenlabs" ? "ElevenLabs voice" : "System voice";
  return `${speechLabel} · ${voiceLabel}`;
}

function shouldPromptBeforeListening() {
  return appState.voice.enabled && serverTranscriptionEnabled();
}

function setHeard(text) {
  heardText.textContent = text || "Nothing yet.";
}

function setReply(text) {
  replyText.textContent = text || "Ready.";
}

function resolveSpeechWaiters() {
  const waiters = appState.speechWaiters.splice(0);
  waiters.forEach((resolve) => resolve());
}

function waitForSpeechCompletion() {
  return new Promise((resolve) => {
    appState.speechWaiters.push(resolve);
  });
}

function renderActions(items = []) {
  const source = items.filter(Boolean).slice(0, 2);
  actionFeed.innerHTML = "";
  actionFeed.hidden = source.length === 0;

  source.forEach((item) => {
    const pill = document.createElement("div");
    pill.className = "action-pill";
    pill.innerHTML = `<strong>${truncate(item.label || "Action", 18)}</strong><span>${truncate(item.detail || "", 80)}</span>`;
    actionFeed.appendChild(pill);
  });
}

function clearSilenceTimer() {
  if (!appState.silenceTimer) return;
  window.clearTimeout(appState.silenceTimer);
  appState.silenceTimer = null;
}

function stopRecordingMonitor() {
  if (!appState.recordingMonitorId) return;
  window.cancelAnimationFrame(appState.recordingMonitorId);
  appState.recordingMonitorId = 0;
}

function scheduleAutoStop(delay = 2200) {
  clearSilenceTimer();
  appState.silenceTimer = window.setTimeout(() => {
    if (!appState.recognitionActive || !appState.recognition) return;
    appState.manualStopRequested = true;
    appState.recognition.stop();
  }, delay);
}

function updateMode(mode, subtext = "", hint = "") {
  appState.mode = mode;
  document.body.className = `state-${mode}`;
  stateText.textContent = modeCopy[mode]?.label || "Idle";
  stateSubtext.textContent = subtext || modeCopy[mode]?.subtext || "Ready.";
  hintText.textContent = hint || modeCopy[mode]?.hint || "Click the orb and speak naturally.";
}

async function syncMode(mode, partialTranscript = "", subtext = "", hint = "") {
  updateMode(mode, subtext, hint);
  try {
    await fetch("/api/assistant/mode", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode, partialTranscript }),
    });
  } catch {
    // Keep the local HUD responsive even if the backend misses a mode update.
  }
}

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.error || `Request failed with status ${response.status}`);
  }
  return payload;
}

async function loadAssistantState() {
  try {
    const payload = await fetchJson("/api/assistant/state");
    const assistant = payload.assistant || {};
    const voice = payload.config?.voice || {};
    const speechInput = payload.config?.speechInput || {};

    appState.voice = {
      provider: voice.provider || "system",
      enabled: voice.enabled !== false,
      defaultSpokenResponses: voice.defaultSpokenResponses !== false,
    };
    appState.speechInput = {
      provider: speechInput.provider || "browser",
      silenceMs: Number(speechInput.silenceMs || 2200),
      maxRecordingMs: Number(speechInput.maxRecordingMs || 15000),
    };

    if (!appState.recognitionActive && !appState.recordingActive) {
      setHeard(assistant.lastHeard || heardText.textContent);
    }
    if (!appState.processing && !appState.speaking && !appState.recordingActive) {
      setReply(assistant.lastReply || replyText.textContent);
      renderActions(assistant.actions || []);
      updateMode(assistant.mode || "idle");
    }

    if (!appState.recordingActive && !appState.recognitionActive && !appState.processing) {
      setStatus(idleStatus());
    }
  } catch {
    setStatus("Assistant unavailable.");
  }
}

async function ensureAudioContext() {
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextClass) return;
  if (!appState.audioContext) {
    appState.audioContext = new AudioContextClass();
  }
  if (appState.audioContext.state === "suspended") {
    await appState.audioContext.resume();
  }
}

async function ensureMicrophone() {
  if (appState.micReady) return;

  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    },
  });

  appState.micStream = stream;
  await ensureAudioContext();

  if (appState.audioContext) {
    const source = appState.audioContext.createMediaStreamSource(stream);
    const analyser = appState.audioContext.createAnalyser();
    analyser.fftSize = 256;
    source.connect(analyser);
    appState.micAnalyser = analyser;
  }

  appState.micReady = true;
  setStatus("Microphone ready.");
}

function setupOutputAnalyser() {
  if (!appState.audioContext || appState.outputSourceNode) return;
  appState.outputSourceNode = appState.audioContext.createMediaElementSource(speechAudio);
  appState.outputAnalyser = appState.audioContext.createAnalyser();
  appState.outputAnalyser.fftSize = 256;
  appState.outputSourceNode.connect(appState.outputAnalyser);
  appState.outputSourceNode.connect(appState.audioContext.destination);
}

function cleanupSpeechUrl() {
  if (!appState.currentSpeechUrl) return;
  URL.revokeObjectURL(appState.currentSpeechUrl);
  appState.currentSpeechUrl = "";
}

async function notifySpeechFinished() {
  if (appState.speechFinishNotified) return;
  appState.speechFinishNotified = true;
  await fetch("/api/assistant/tts-finished", { method: "POST" }).catch(() => {});
}

async function finishSpeechPlayback() {
  const wasSpeaking = appState.speaking || Boolean(appState.currentSpeechUrl);
  appState.speaking = false;
  cleanupSpeechUrl();
  if (wasSpeaking) {
    await notifySpeechFinished();
  }
  resolveSpeechWaiters();

  if (!appState.pendingListenStart && !appState.recognitionActive && !appState.processing) {
    updateMode("idle");
    setStatus(idleStatus());
  }
}

async function stopAssistantAudio() {
  const wasActive = appState.speaking || !speechAudio.paused;
  if (!wasActive) {
    cleanupSpeechUrl();
    resolveSpeechWaiters();
    return;
  }

  const finished = waitForSpeechCompletion();
  speechAudio.pause();
  speechAudio.currentTime = 0;
  await finished;
}

async function playAssistantSpeech(text, options = {}) {
  if (!text) {
    updateMode("idle");
    setStatus(idleStatus());
    return;
  }

  const { awaitEnd = false, status = "Speaking.", mode = "speaking" } = options;

  await ensureAudioContext();
  await stopAssistantAudio();

  const finished = awaitEnd ? waitForSpeechCompletion() : null;
  try {
    const response = await fetch("/api/assistant/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });

    if (!response.ok) {
      const payload = await response.json().catch(() => ({ error: "Unable to synthesize speech." }));
      throw new Error(payload.error || "Unable to synthesize speech.");
    }

    const blob = await response.blob();
    appState.currentSpeechUrl = URL.createObjectURL(blob);
    speechAudio.src = appState.currentSpeechUrl;
    setupOutputAnalyser();
    appState.speaking = true;
    appState.speechFinishNotified = false;
    updateMode(mode);
    setStatus(status);
    await speechAudio.play();

    if (finished) {
      await finished;
    }
  } catch (error) {
    resolveSpeechWaiters();
    throw error;
  }
}

async function transcribeCapturedAudio(blob) {
  appState.processing = true;
  setStatus("Transcribing.");
  updateMode("transcribing", "Turning your voice into text.", "One moment.");

  try {
    const mimeType = blob.type || "audio/webm";
    const payload = await fetchJson("/api/assistant/transcribe", {
      method: "POST",
      headers: {
        "Content-Type": mimeType,
        "X-Filename": guessRecordingFilename(mimeType),
      },
      body: blob,
    });

    const transcript = String(payload.transcript || "").trim();
    if (!transcript) {
      throw new Error("I did not catch that clearly.");
    }

    setHeard(transcript);
    await executeTranscript(transcript);
  } catch (error) {
    appState.processing = false;
    const message = error instanceof Error ? error.message : "Unable to transcribe your voice.";
    setReply(message);
    renderActions([{ label: "Voice", detail: message }]);
    setStatus("Transcription failed.");
    updateMode("idle", "Try again.", "Click the orb and speak again.");
  }
}

async function startRecordedListening() {
  if (typeof MediaRecorder === "undefined") {
    setReply("This runtime does not support recorded voice capture.");
    setStatus("MediaRecorder unavailable.");
    updateMode("idle", "Voice capture unavailable.", "This build needs a browser runtime with MediaRecorder.");
    return;
  }

  const mimeType = chooseRecordingMimeType();
  const recorder = mimeType ? new MediaRecorder(appState.micStream, { mimeType }) : new MediaRecorder(appState.micStream);

  appState.recordingChunks = [];
  appState.recordingStartedAt = Date.now();
  appState.lastSpeechAt = Date.now();
  appState.speechDetectedInRecording = false;
  appState.recordingActive = true;
  appState.mediaRecorder = recorder;

  recorder.ondataavailable = (event) => {
    if (event.data && event.data.size > 0) {
      appState.recordingChunks.push(event.data);
    }
  };

  recorder.onstop = () => {
    const chunks = appState.recordingChunks.slice();
    appState.recordingChunks = [];
    appState.recordingActive = false;
    appState.mediaRecorder = null;
    stopRecordingMonitor();

    const blob = new Blob(chunks, { type: recorder.mimeType || mimeType || "audio/webm" });
    if (!chunks.length || blob.size < 1024) {
      setStatus("No voice captured.");
      updateMode("idle", "I did not hear enough.", "Click the orb and try again.");
      return;
    }

    void transcribeCapturedAudio(blob);
  };

  recorder.start(250);
  setStatus("Listening.");
  updateMode("listening");
  monitorRecordedSpeech();
}

function ensureRecognition() {
  if (appState.recognition) return true;

  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognition) {
    setReply("Speech recognition is not available in this runtime.");
    setStatus("Speech recognition unavailable.");
    updateMode("idle", "Voice input is unavailable.", "This build needs browser speech recognition support.");
    return false;
  }

  const recognition = new SpeechRecognition();
  recognition.interimResults = true;
  recognition.continuous = true;
  recognition.lang = "en-US";
  recognition.maxAlternatives = 1;

  recognition.onstart = () => {
    appState.recognitionActive = true;
    appState.finalTranscript = "";
    appState.manualStopRequested = false;
    appState.lastSpeechAt = Date.now();
    clearSilenceTimer();
    setStatus("Listening.");
    void syncMode("listening");
  };

  recognition.onspeechstart = () => {
    appState.lastSpeechAt = Date.now();
    clearSilenceTimer();
    void stopAssistantAudio();
    updateMode("listening");
  };

  recognition.onspeechend = () => {
    scheduleAutoStop();
  };

  recognition.onresult = (event) => {
    let interim = "";
    let finalText = appState.finalTranscript;

    for (let index = event.resultIndex; index < event.results.length; index += 1) {
      const transcript = event.results[index][0].transcript.trim();
      if (event.results[index].isFinal) {
        finalText = `${finalText} ${transcript}`.trim();
      } else {
        interim = `${interim} ${transcript}`.trim();
      }
    }

    appState.finalTranscript = finalText;
    appState.lastSpeechAt = Date.now();
    clearSilenceTimer();
    if (finalText || interim) {
      setHeard(finalText || interim);
    }

    if (interim) {
      void syncMode("transcribing", interim);
      scheduleAutoStop(2600);
      return;
    }

    if (finalText) {
      updateMode("transcribing", "Still listening.", "Pause briefly or click again when you are done.");
      scheduleAutoStop(1800);
    }
  };

  recognition.onerror = (event) => {
    appState.recognitionActive = false;
    clearSilenceTimer();
    const error = event?.error || "unknown";
    if (error !== "aborted" && error !== "no-speech") {
      setReply("I could not catch that clearly.");
      setStatus(`Mic error: ${error}.`);
    } else if (!appState.processing && !appState.speaking) {
      setStatus(idleStatus());
    }

    if (!appState.processing && !appState.speaking) {
      updateMode("idle");
    }
  };

  recognition.onend = () => {
    appState.recognitionActive = false;
    clearSilenceTimer();
    const transcript = appState.finalTranscript.trim();
    appState.finalTranscript = "";

    if (transcript) {
      void executeTranscript(transcript);
      return;
    }

    if (!appState.processing && !appState.speaking) {
      updateMode("idle");
      setStatus(idleStatus());
    }
  };

  appState.recognition = recognition;
  return true;
}

async function startListening() {
  if (appState.processing) return;

  try {
    await ensureMicrophone();
  } catch {
    setReply("I need microphone access before I can listen.");
    setStatus("Microphone access denied.");
    updateMode("idle", "Microphone unavailable.", "Allow microphone access and try again.");
    return;
  }

  if (!serverTranscriptionEnabled() && !ensureRecognition()) return;

  await ensureAudioContext();
  await stopAssistantAudio();

  if (appState.recognitionActive) return;

  const beginRecognition = async () => {
    if (appState.recognitionActive) return;
    try {
      appState.manualStopRequested = false;
      setReply("Speak now.");
      updateMode("listening", "I am listening.", "Pause briefly or click again when you are done.");
      setStatus("Listening.");
      appState.recognition.start();
    } catch {
      setReply("I could not open the microphone correctly.");
      setStatus("Unable to start browser listening.");
    }
  };

  if (shouldPromptBeforeListening()) {
    appState.pendingListenStart = true;
    setReply("Listening for your request.");
    updateMode("speaking", "Prompting.", "Speak right after the voice cue.");
    setStatus("Prompting.");
    try {
      await playAssistantSpeech("I'm listening.", {
        awaitEnd: true,
        status: "Prompting.",
        mode: "speaking",
      });
    } catch {
      setStatus("Voice prompt unavailable. Listening directly.");
    } finally {
      appState.pendingListenStart = false;
    }
  } else {
    setReply("Speak now.");
  }

  if (serverTranscriptionEnabled()) {
    await startRecordedListening();
    return;
  }

  await beginRecognition();
}

function stopListening() {
  if (appState.recordingActive && appState.mediaRecorder) {
    stopRecordingMonitor();
    if (appState.mediaRecorder.state !== "inactive") {
      appState.mediaRecorder.stop();
    }
    setStatus("Finishing capture.");
    updateMode("transcribing", "Finalizing your request.", "Turning your voice into text.");
    return;
  }

  if (!appState.recognitionActive || !appState.recognition) return;
  appState.manualStopRequested = true;
  clearSilenceTimer();
  appState.recognition.stop();
}

async function executeTranscript(transcript) {
  if (!transcript) return;

  appState.processing = true;
  setHeard(transcript);
  renderActions([]);
  setStatus("Thinking.");
  await syncMode("thinking");

  try {
    const payload = await fetchJson("/api/assistant/command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ transcript }),
    });

    const result = payload.result || {};
    const displayResponse = result.displayResponse || result.spokenResponse || "Done.";
    const spokenResponse = result.spokenResponse || displayResponse;
    const actions = result.actionFeed || [];

    setReply(displayResponse);
    renderActions(actions);

    if (actions.length) {
      updateMode("acting", truncate(actions[0].detail || "Working."), "Working through it.");
      setStatus("Acting.");
      await new Promise((resolve) => window.setTimeout(resolve, 240));
    }

    appState.processing = false;
    await playAssistantSpeech(spokenResponse);
    await loadAssistantState();
  } catch (error) {
    appState.processing = false;
    const message = error instanceof Error ? error.message : "Unable to complete that request.";
    setReply(message);
    renderActions([{ label: "Error", detail: message }]);
    setStatus("Request failed.");
    updateMode("idle", "Try again.", "Click the orb and speak again.");
  }
}

async function handleOrbInteraction() {
  if (appState.pendingListenStart) {
    appState.pendingListenStart = false;
    await stopAssistantAudio();
    if (serverTranscriptionEnabled()) {
      await startRecordedListening();
      return;
    }
    if (!appState.recognitionActive) {
      try {
        appState.manualStopRequested = false;
        appState.recognition?.start();
      } catch {
        setStatus("Listening.");
      }
    }
    return;
  }

  if (appState.recognitionActive || appState.recordingActive) {
    stopListening();
    return;
  }

  if (appState.speaking) {
    await stopAssistantAudio();
  }

  await startListening();
}

function readAnalyserLevel(analyser) {
  if (!analyser) return 0;
  const values = new Uint8Array(analyser.frequencyBinCount);
  analyser.getByteFrequencyData(values);
  const total = values.reduce((sum, value) => sum + value, 0);
  return total / values.length / 255;
}

function serverTranscriptionEnabled() {
  return appState.speechInput.provider && appState.speechInput.provider !== "browser";
}

function chooseRecordingMimeType() {
  if (typeof MediaRecorder === "undefined") return "";
  const candidates = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/mp4",
    "audio/ogg;codecs=opus",
  ];
  return candidates.find((candidate) => MediaRecorder.isTypeSupported(candidate)) || "";
}

function guessRecordingFilename(mimeType) {
  if (mimeType.includes("mp4")) return "speech.m4a";
  if (mimeType.includes("ogg")) return "speech.ogg";
  return "speech.webm";
}

function monitorRecordedSpeech() {
  if (!appState.recordingActive) return;

  const now = Date.now();
  const level = readAnalyserLevel(appState.micAnalyser);
  if (level > 0.05) {
    appState.lastSpeechAt = now;
    appState.speechDetectedInRecording = true;
    updateMode("listening", "I am listening.", "Pause briefly or click again when you are done.");
  }

  const silenceMs = appState.speechInput.silenceMs || 2200;
  const maxRecordingMs = appState.speechInput.maxRecordingMs || 15000;
  const elapsed = now - appState.recordingStartedAt;

  if (elapsed >= maxRecordingMs) {
    stopListening();
    return;
  }

  if (appState.speechDetectedInRecording && now - appState.lastSpeechAt >= silenceMs && elapsed > 1200) {
    stopListening();
    return;
  }

  appState.recordingMonitorId = window.requestAnimationFrame(monitorRecordedSpeech);
}

function drawOrb() {
  const width = orbCanvas.width;
  const height = orbCanvas.height;
  const centerX = width / 2;
  const centerY = height / 2;
  const time = performance.now() / 1000;

  canvasContext.clearRect(0, 0, width, height);
  canvasContext.save();
  canvasContext.translate(centerX, centerY);

  let energy = 0.12;
  if (appState.speaking && appState.outputAnalyser) {
    energy = Math.max(0.14, readAnalyserLevel(appState.outputAnalyser));
  } else if ((appState.mode === "listening" || appState.mode === "transcribing") && appState.micAnalyser) {
    energy = Math.max(0.14, readAnalyserLevel(appState.micAnalyser));
  } else if (appState.mode === "thinking" || appState.mode === "acting") {
    energy = 0.22 + Math.sin(time * 2.1) * 0.05;
  } else {
    energy = 0.1 + Math.sin(time * 1.1) * 0.02;
  }

  const isWorking = appState.mode === "thinking" || appState.mode === "acting";
  const stroke = isWorking ? "#e6b37a" : "#89dff1";
  const strokeSoft = isWorking ? "rgba(230, 179, 122, 0.22)" : "rgba(137, 223, 241, 0.24)";

  const glow = canvasContext.createRadialGradient(0, 0, 26, 0, 0, 176);
  glow.addColorStop(0, isWorking ? "rgba(230, 179, 122, 0.22)" : "rgba(137, 223, 241, 0.2)");
  glow.addColorStop(0.58, isWorking ? "rgba(230, 179, 122, 0.05)" : "rgba(137, 223, 241, 0.04)");
  glow.addColorStop(1, "rgba(0, 0, 0, 0)");

  canvasContext.beginPath();
  canvasContext.arc(0, 0, 144 + energy * 22, 0, Math.PI * 2);
  canvasContext.fillStyle = glow;
  canvasContext.fill();

  canvasContext.save();
  canvasContext.rotate(Math.sin(time * 0.2) * 0.06);
  canvasContext.beginPath();
  canvasContext.ellipse(0, 18, 128, 46 + energy * 10, 0, 0, Math.PI * 2);
  canvasContext.strokeStyle = strokeSoft;
  canvasContext.lineWidth = 1.4;
  canvasContext.stroke();

  canvasContext.beginPath();
  canvasContext.ellipse(0, -18, 94, 142, Math.sin(time * 0.35) * 0.25, 0, Math.PI * 2);
  canvasContext.strokeStyle = "rgba(137, 223, 241, 0.12)";
  canvasContext.lineWidth = 1;
  canvasContext.stroke();
  canvasContext.restore();

  canvasContext.beginPath();
  canvasContext.moveTo(-10, -126);
  canvasContext.lineTo(-3, 126);
  canvasContext.strokeStyle = "rgba(255, 255, 255, 0.06)";
  canvasContext.lineWidth = 1;
  canvasContext.stroke();

  const arcSegments = 5;
  for (let index = 0; index < arcSegments; index += 1) {
    const start = time * 0.9 + index * 0.82;
    const span = 0.34 + energy * 0.34;
    const radius = 108 + index * 10;
    canvasContext.beginPath();
    canvasContext.arc(0, 0, radius, start, start + span);
    canvasContext.strokeStyle = index % 2 === 0 ? stroke : "rgba(255, 255, 255, 0.08)";
    canvasContext.lineWidth = index === 0 ? 3 : 1.3;
    canvasContext.lineCap = "round";
    canvasContext.stroke();
  }

  const points = 84;
  const baseRadius = 118;
  const depth = 24;
  canvasContext.beginPath();
  for (let index = 0; index <= points; index += 1) {
    const angle = (index / points) * Math.PI * 2;
    const wave = Math.sin(time * 2.2 + angle * 5.2) + Math.cos(time * 1.4 - angle * 3.1) * 0.5;
    const radius = baseRadius + wave * depth * energy;
    const x = Math.cos(angle) * radius;
    const y = Math.sin(angle) * radius;
    if (index === 0) {
      canvasContext.moveTo(x, y);
    } else {
      canvasContext.lineTo(x, y);
    }
  }
  canvasContext.closePath();
  canvasContext.strokeStyle = stroke;
  canvasContext.lineWidth = 2.4;
  canvasContext.stroke();

  canvasContext.beginPath();
  canvasContext.arc(0, 0, 82 + energy * 10, 0, Math.PI * 2);
  canvasContext.fillStyle = isWorking ? "rgba(230, 179, 122, 0.1)" : "rgba(137, 223, 241, 0.11)";
  canvasContext.fill();

  canvasContext.beginPath();
  canvasContext.arc(0, 0, 44 + energy * 6, 0, Math.PI * 2);
  canvasContext.fillStyle = "rgba(245, 251, 252, 0.78)";
  canvasContext.fill();

  canvasContext.restore();
  window.requestAnimationFrame(drawOrb);
}

orbStage.addEventListener("click", () => {
  void handleOrbInteraction();
});

orbStage.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  event.preventDefault();
  void handleOrbInteraction();
});

speechAudio.addEventListener("ended", async () => {
  await finishSpeechPlayback();
});

speechAudio.addEventListener("pause", async () => {
  if (speechAudio.ended) return;
  await finishSpeechPlayback();
});

if (desktopApi) {
  desktopApi.onShortcutPtt(() => {
    void handleOrbInteraction();
  });
}

renderActions([]);
setHeard("Nothing yet.");
setReply("Ready.");
updateMode("idle");
setStatus("Initializing voice systems.");
drawOrb();
loadAssistantState();
window.setInterval(loadAssistantState, 8000);
