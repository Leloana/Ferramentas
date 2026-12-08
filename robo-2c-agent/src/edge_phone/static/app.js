// Cabeça do robô: câmera, microfone com VAD, fala e cor de estado.
"use strict";

const FOTO = 1, AUDIO = 2, FALA = 3;
const ROSTOS = { azul: "👂", verde: "🙂", vermelho: "😕", cinza: "🤖" };

// VAD por energia. Ajuste se o barulho do robô disparar falas falsas.
// Enquanto o robô fala, o limiar sobe (limiarInterromper) e precisa de interromperMs de voz
// seguida pra contar como "falou por cima": evita que a própria voz do robô o interrompa.
// ?interromper=0 na URL desliga a interrupção.
const VAD = { limiar: 0.02, silencioMs: 800, minFalaMs: 350, maxFalaMs: 12000,
              limiarInterromper: 0.1, interromperMs: 500,
              interromper: new URLSearchParams(location.search).get("interromper") !== "0" };

const $ = (id) => document.getElementById(id);
let ws = null, video = $("preview"), falando = false, wakeLock = null;
let audioCtx = null;
// Fila de fala: cada frase chega como um WAV e toca logo depois da anterior.
let fontes = [], fimDaFila = 0, timerFim = null;

function setEstado(cor, texto) {
  document.body.classList.remove("azul", "verde", "vermelho", "cinza");
  document.body.classList.add(cor);
  $("rosto").textContent = ROSTOS[cor] || "🤖";
  if (texto !== undefined) $("texto").textContent = texto;
}

// ---------------------------------------------------------------- conexão
function conectar() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.binaryType = "arraybuffer";
  ws.onopen = () => {
    $("conexao").textContent = "conectado"; ws.send(JSON.stringify({ type: "hello" }));
    if (cameras.length) enviarTexto({ type: "cameras", lista: cameras.map((c) => c.nome), atual: cameraAtual });
  };
  ws.onclose = () => {
    $("conexao").textContent = "desconectado";
    setEstado("vermelho", "Sem conexão com o PC");
    setTimeout(conectar, 1500);
  };
  ws.onmessage = async (ev) => {
    if (typeof ev.data !== "string") {
      const b = new Uint8Array(ev.data);
      if (b[0] === FALA) tocar(b.slice(1).buffer);
      return;
    }
    const m = JSON.parse(ev.data);
    if (m.type === "estado") { setEstado(m.cor, m.texto); $("sub").textContent = ""; }
    else if (m.type === "log") $("sub").textContent = m.texto;
    else if (m.type === "foto") enviarFoto();
    else if (m.type === "calar") calar(false);
    else if (m.type === "recarregar") { sessionStorage.setItem("auto", "1"); location.reload(); }
    else if (m.type === "camera") abrirCamera(m.indice).catch((e) => enviarTexto({ type: "cameras", erro: String(e) }));
    else if (m.type === "mostrar") mostrar(m.jpeg_b64);
  };
}
setInterval(() => { if (ws && ws.readyState === 1) ws.send(JSON.stringify({ type: "ping" })); }, 1000);

function enviarBinario(tipo, buf) {
  if (!ws || ws.readyState !== 1) return;
  const out = new Uint8Array(buf.byteLength + 1);
  out[0] = tipo; out.set(new Uint8Array(buf), 1);
  ws.send(out.buffer);
}

// ---------------------------------------------------------------- câmera
// O Chrome no Android lista cada câmera traseira (principal, ultra-angular...) como um
// dispositivo. O PC pode trocar com {"type":"camera","indice":n}; a escolha fica salva.
let cameras = [], cameraAtual = -1;

async function listarCameras() {
  const devs = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput");
  cameras = devs.map((d, i) => ({ indice: i, id: d.deviceId, nome: d.label || `câmera ${i}` }));
  return cameras;
}

async function abrirCamera(indice, traseira = true) {
  if (video.srcObject) video.srcObject.getTracks().forEach((t) => t.stop());
  if (indice === null) {
    const salvo = localStorage.getItem("camera");
    indice = salvo !== null ? Number(salvo) : null;
  }
  await listarCameras().catch(() => {});
  let restricao = { facingMode: traseira ? "environment" : "user" };
  if (indice !== null && cameras[indice]) restricao = { deviceId: { exact: cameras[indice].id } };
  const stream = await navigator.mediaDevices.getUserMedia({
    video: { ...restricao, width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false,
  });
  video.srcObject = stream;
  try { await video.play(); } catch (e) {}
  const track = stream.getVideoTracks()[0];
  // Alguns aparelhos expõem a ultra-angular como zoom < 1 na câmera principal
  const cap = track.getCapabilities ? track.getCapabilities() : {};
  if (cap.zoom && cap.zoom.min < 1) {
    try { await track.applyConstraints({ advanced: [{ zoom: cap.zoom.min }] }); } catch (e) {}
  }
  await listarCameras().catch(() => {});  // depois da permissão os nomes aparecem
  const id = track.getSettings().deviceId;
  cameraAtual = cameras.findIndex((c) => c.id === id);
  if (indice !== null) localStorage.setItem("camera", String(indice));
  enviarTexto({ type: "cameras", lista: cameras.map((c) => c.nome), atual: cameraAtual,
                zoom: cap.zoom ? [cap.zoom.min, cap.zoom.max] : null });
}
async function enviarFoto() {
  if (!video.videoWidth || video.paused) {
    try { await video.play(); } catch (e) {}
    for (let i = 0; i < 20 && !video.videoWidth; i++) await new Promise((r) => setTimeout(r, 100));
  }
  if (!video.videoWidth) { enviarTexto({ type: "erro", texto: "câmera sem imagem" }); return; }
  const c = document.createElement("canvas");
  const escala = Math.min(1, 1280 / video.videoWidth);
  c.width = video.videoWidth * escala; c.height = video.videoHeight * escala;
  c.getContext("2d").drawImage(video, 0, 0, c.width, c.height);
  const blob = await new Promise((r) => c.toBlob(r, "image/jpeg", 0.85));
  enviarBinario(FOTO, await blob.arrayBuffer());
}

function mostrar(b64) {
  const img = $("foto");
  img.src = "data:image/jpeg;base64," + b64;
  img.style.display = "block";
  clearTimeout(mostrar.t);
  mostrar.t = setTimeout(() => (img.style.display = "none"), 6000);
}
$("foto").onclick = () => ($("foto").style.display = "none");

// ---------------------------------------------------------------- fala do robô
async function tocar(buf) {
  try {
    const audio = await audioCtx.decodeAudioData(buf);
    const src = audioCtx.createBufferSource();
    src.buffer = audio; src.connect(audioCtx.destination);
    const inicio = Math.max(audioCtx.currentTime + 0.02, fimDaFila);
    src.start(inicio);
    fimDaFila = inicio + audio.duration;
    fontes.push(src);
    falando = true;  // não escuta a própria voz (a não ser pra interromper)
    src.onended = () => {
      fontes = fontes.filter((f) => f !== src);
      if (fontes.length === 0) {
        clearTimeout(timerFim);
        timerFim = setTimeout(() => {
          if (fontes.length === 0) { falando = false; enviarTexto({ type: "fala_fim" }); }
        }, 300);
      }
    };
  } catch (e) { console.error("tocar", e); }
}

function calar(avisar) {
  for (const f of fontes) { try { f.stop(); } catch (e) {} }
  fontes = []; fimDaFila = 0; falando = false;
  clearTimeout(timerFim);
  if (avisar) enviarTexto({ type: "interromper" });
}

function enviarTexto(obj) {
  if (ws && ws.readyState === 1) ws.send(JSON.stringify(obj));
}

// ---------------------------------------------------------------- microfone + VAD
const WORKLET = `
class Cap extends AudioWorkletProcessor {
  process(inputs) { const ch = inputs[0][0]; if (ch) this.port.postMessage(ch.slice(0)); return true; }
}
registerProcessor("cap", Cap);`;

async function iniciarMic(stream) {
  const url = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
  await audioCtx.audioWorklet.addModule(url);
  const src = audioCtx.createMediaStreamSource(stream);
  const node = new AudioWorkletNode(audioCtx, "cap");
  src.connect(node);
  const sr = audioCtx.sampleRate;
  let partes = [], emFala = false, inicio = 0, ultimoSom = 0, preRoll = [], vozPorCima = 0;

  node.port.onmessage = (ev) => {
    const ch = ev.data;
    let s = 0; for (let i = 0; i < ch.length; i++) s += ch[i] * ch[i];
    const rms = Math.sqrt(s / ch.length);
    const agora = performance.now();
    $("mic").textContent = "mic: " + "▮".repeat(Math.min(10, Math.round(rms * 200)));
    const msQuadro = (ch.length / sr) * 1000;
    if (falando) {
      emFala = false; partes = [];
      if (VAD.interromper && rms > VAD.limiarInterromper) vozPorCima += msQuadro;
      else vozPorCima = Math.max(0, vozPorCima - msQuadro / 2);
      preRoll.push(ch); if (preRoll.length > 120) preRoll.shift();
      if (vozPorCima < VAD.interromperMs) return;
      // Falou por cima: corta o robô e começa a gravar já com o pedaço que veio antes.
      vozPorCima = 0;
      calar(true);
      emFala = true; inicio = agora - VAD.interromperMs; ultimoSom = agora;
      partes = preRoll.slice(); preRoll = [];
      document.body.classList.add("ouvindo-voz");
      return;
    }
    if (rms > VAD.limiar) {
      if (!emFala) { emFala = true; inicio = agora; partes = preRoll.slice(); document.body.classList.add("ouvindo-voz"); }
      ultimoSom = agora;
    }
    if (emFala) {
      partes.push(ch);
      const dur = agora - inicio;
      if (agora - ultimoSom > VAD.silencioMs || dur > VAD.maxFalaMs) {
        emFala = false; document.body.classList.remove("ouvindo-voz");
        if (dur - VAD.silencioMs >= VAD.minFalaMs) enviarBinario(AUDIO, paraWav(partes, sr));
        partes = [];
      }
    } else {
      preRoll.push(ch); if (preRoll.length > 120) preRoll.shift();  // ~0,3 s antes do disparo
    }
  };
}

function paraWav(partes, srIn) {
  const total = partes.reduce((n, p) => n + p.length, 0);
  const tudo = new Float32Array(total); let o = 0;
  for (const p of partes) { tudo.set(p, o); o += p.length; }
  // Normalmente o AudioContext já roda a 16 kHz. Se não deu, faz média por bloco (filtro simples
  // contra aliasing) em vez de pegar uma amostra a cada N.
  const srOut = 16000, razao = srIn / srOut, n = Math.floor(total / razao);
  const pcm = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    const a = Math.floor(i * razao), b = Math.max(a + 1, Math.floor((i + 1) * razao));
    let soma = 0; for (let k = a; k < b; k++) soma += tudo[k];
    const v = Math.max(-1, Math.min(1, soma / (b - a)));
    pcm[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
  }
  const buf = new ArrayBuffer(44 + pcm.byteLength), dv = new DataView(buf);
  const w = (o, s) => [...s].forEach((c, i) => dv.setUint8(o + i, c.charCodeAt(0)));
  w(0, "RIFF"); dv.setUint32(4, 36 + pcm.byteLength, true); w(8, "WAVE"); w(12, "fmt ");
  dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
  dv.setUint32(24, srOut, true); dv.setUint32(28, srOut * 2, true); dv.setUint16(32, 2, true);
  dv.setUint16(34, 16, true); w(36, "data"); dv.setUint32(40, pcm.byteLength, true);
  new Int16Array(buf, 44).set(pcm);
  return buf;
}

// ---------------------------------------------------------------- início
async function manterTelaAcesa() {
  try {
    wakeLock = await navigator.wakeLock.request("screen");
    wakeLock.addEventListener("release", () => (wakeLock = null));
  } catch (e) { console.warn("wakeLock", e); }
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && !wakeLock) manterTelaAcesa();
});

// Toque em qualquer lugar libera o som se o navegador tiver suspendido o áudio
document.addEventListener("click", () => { if (audioCtx && audioCtx.state === "suspended") audioCtx.resume(); });
window.addEventListener("load", () => {
  if (sessionStorage.getItem("auto") === "1") { sessionStorage.removeItem("auto"); $("iniciar").click(); }
});

$("iniciar").onclick = async () => {
  if (!navigator.mediaDevices || !window.isSecureContext) {
    setEstado("vermelho", "Precisa de origem segura");
    $("sub").textContent = "Ative chrome://flags/#unsafely-treat-insecure-origin-as-secure com " + location.origin + " ou use https.";
    return;
  }
  try {
    try { audioCtx = new AudioContext({ sampleRate: 16000 }); }
    catch (e) { audioCtx = new AudioContext(); }
    // Câmera de trás (a que olha pra frente do robô quando a tela fica virada pra você).
    const traseira = new URLSearchParams(location.search).get("camera") !== "frontal";
    const audioStream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    await abrirCamera(null, traseira);
    await iniciarMic(audioStream);
    await manterTelaAcesa();
    try { await document.documentElement.requestFullscreen(); } catch (e) {}
    $("iniciar").remove();
    document.body.classList.add("pronto");
    conectar();
  } catch (e) {
    setEstado("vermelho", "Não consegui abrir câmera/mic");
    $("sub").textContent = String(e);
  }
};

$("entrada").onsubmit = (ev) => {
  ev.preventDefault();
  const t = $("campo").value.trim();
  if (t && ws && ws.readyState === 1) ws.send(JSON.stringify({ type: "texto", texto: t }));
  $("campo").value = "";
};
