const startBtn = document.querySelector("#startBtn");
const stopBtn = document.querySelector("#stopBtn");
const statusEl = document.querySelector("#status");
const logEl = document.querySelector("#log");

let ws = null;
let stream = null;
let audioContext = null;
let workletNode = null;
let nextPlayTime = 0;
let ttsPlayingTimer = null;
let microphoneStarted = false;

startBtn.addEventListener("click", startMeeting);
stopBtn.addEventListener("click", stopMeeting);

async function startMeeting() {
  try {
    startBtn.disabled = true;
    stopBtn.disabled = false;
    setStatus("连接中");

    audioContext = new AudioContext();
    nextPlayTime = audioContext.currentTime;

    ws = new WebSocket(wsUrl());
    ws.binaryType = "arraybuffer";
    ws.onmessage = async (event) => {
      await handleServerEvent(JSON.parse(event.data));
    };
    ws.onclose = () => {
      setStatus("已断开");
      stopLocalAudio();
    };

    await waitForSocketOpen(ws);
    ws.onerror = () => appendLine("WebSocket 连接异常", "error");
  } catch (error) {
    appendLine(`启动失败：${error.message || error}`, "error");
    stopLocalAudio();
    setStatus("启动失败");
  }
}

async function startMicrophone() {
  if (microphoneStarted) {
    return;
  }
  if (!audioContext) {
    audioContext = new AudioContext();
    nextPlayTime = audioContext.currentTime;
  }
  microphoneStarted = true;

  stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
      channelCount: 1,
    },
  });

  await audioContext.audioWorklet.addModule("/static/pcm-worklet.js");
  const source = audioContext.createMediaStreamSource(stream);
  workletNode = new AudioWorkletNode(audioContext, "pcm-worklet");
  const silentGain = audioContext.createGain();
  silentGain.gain.value = 0;

  workletNode.port.onmessage = (event) => {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(event.data);
    }
  };

  source.connect(workletNode);
  workletNode.connect(silentGain).connect(audioContext.destination);
}

function stopMeeting() {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.close();
  }
  stopLocalAudio();
  setStatus("已停止");
}

function stopLocalAudio() {
  if (stream) {
    stream.getTracks().forEach((track) => track.stop());
  }
  if (workletNode) {
    workletNode.disconnect();
  }
  if (audioContext) {
    audioContext.close();
  }
  stream = null;
  workletNode = null;
  audioContext = null;
  microphoneStarted = false;
  startBtn.disabled = false;
  stopBtn.disabled = true;
}

async function handleServerEvent(event) {
  switch (event.type) {
    case "ready":
      try {
        await startMicrophone();
        setStatus("聆听中");
        appendLine("会议助手已启动。");
      } catch (error) {
        appendLine(`麦克风启动失败：${error.message || error}`, "error");
        stopMeeting();
      }
      break;
    case "state.changed":
      setStatus(formatState(event.state));
      break;
    case "transcript.partial":
      break;
    case "transcript.final":
      appendLine(`会议：${event.text}`);
      break;
    case "assistant.question":
      appendLine(`问题：${event.text}`, "muted");
      break;
    case "assistant.answer":
      break;
    case "tts.start":
      appendLine(`小黄同学：${event.text}`, "answer");
      break;
    case "tts.audio":
      playPcm(event.data, event.sample_rate || 24000);
      break;
    case "error":
      appendLine(`错误：${event.message}`, "error");
      setStatus("错误");
      break;
    default:
      break;
  }
}

function playPcm(base64Audio, sourceRate) {
  if (!audioContext) {
    return;
  }

  notifyTtsPlaying(true);
  const bytes = Uint8Array.from(atob(base64Audio), (char) => char.charCodeAt(0));
  const samples = new Int16Array(bytes.buffer);
  const duration = samples.length / sourceRate;
  const targetLength = Math.ceil(duration * audioContext.sampleRate);
  const buffer = audioContext.createBuffer(1, targetLength, audioContext.sampleRate);
  const channel = buffer.getChannelData(0);

  for (let i = 0; i < targetLength; i += 1) {
    const sourceIndex = Math.min(samples.length - 1, Math.floor((i / targetLength) * samples.length));
    channel[i] = samples[sourceIndex] / 32768;
  }

  const source = audioContext.createBufferSource();
  source.buffer = buffer;
  source.connect(audioContext.destination);

  const startAt = Math.max(audioContext.currentTime, nextPlayTime);
  source.start(startAt);
  nextPlayTime = startAt + duration;

  clearTimeout(ttsPlayingTimer);
  const msUntilDone = Math.max(0, (nextPlayTime - audioContext.currentTime) * 1000) + 150;
  ttsPlayingTimer = setTimeout(() => notifyTtsPlaying(false), msUntilDone);
}

function notifyTtsPlaying(playing) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: "tts.playback", playing }));
  }
}

function waitForSocketOpen(socket) {
  return new Promise((resolve, reject) => {
    socket.onopen = resolve;
    socket.onerror = reject;
  });
}

function wsUrl() {
  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  return `${protocol}://${window.location.host}/ws/meeting`;
}

function setStatus(text) {
  statusEl.textContent = text;
}

function appendLine(text, className = "") {
  const line = document.createElement("p");
  line.className = `line ${className}`.trim();
  line.textContent = text;
  logEl.appendChild(line);
  logEl.scrollTop = logEl.scrollHeight;
}

function formatState(state) {
  const labels = {
    passive_listening: "聆听中",
    waiting_question: "已唤醒",
    second_wait: "等待追问",
    answering: "回答中",
    speaking: "播报中",
  };
  return labels[state] || state;
}
