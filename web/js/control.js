/* IQ MOG operator panel. */

const $ = (id) => document.getElementById(id);

let token = localStorage.getItem("zomi_control_token") || "";
let ws = null;
let reconnectTimer = null;
let lastState = null;
let noticeTimer = null;
let chatSource = "";

function setConn(text, ok) {
  const el = $("conn");
  el.textContent = text;
  el.classList.toggle("ok", !!ok);
}

function showNotice(text, ms = 6000) {
  const el = $("notice");
  el.textContent = text || "—";
  if (noticeTimer) clearTimeout(noticeTimer);
  if (ms > 0) {
    noticeTimer = setTimeout(() => {
      if (el.textContent === text) el.textContent = "—";
    }, ms);
  }
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (token) headers["X-Control-Token"] = token;
  if (options.body !== undefined && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch(path, { ...options, headers });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { raw: text };
  }
  if (!res.ok) {
    if (res.status === 401) {
      $("token").focus();
      throw new Error("Invalid control token. Enter the token from config/show.yaml.");
    }
    throw new Error(data?.detail || data?.raw || `HTTP ${res.status}`);
  }
  return data;
}

async function action(name) {
  try {
    await api(`/api/control/${name}`, { method: "POST" });
    showNotice(`Action: ${name}`, 2500);
  } catch (err) {
    showNotice(`Action failed: ${err.message}`, 8000);
  }
}

async function killShow() {
  if (!confirm("EMERGENCY STOP?\n\nThis halts the quiz and puts it in safe mode.")) {
    return;
  }
  try {
    await api("/api/control/kill", { method: "POST" });
    showNotice("EMERGENCY STOP SENT.", 10000);
  } catch (err) {
    showNotice(`KILL FAILED: ${err.message}`, 12000);
  }
}

async function sendComment(text, user = null, name = null) {
  text = String(text || "").trim();
  if (!text) return;
  try {
    await api("/api/mock/comment", {
      method: "POST",
      body: JSON.stringify({
        user_id: user || $("c-user").value || "mock_viewer",
        nickname: name || $("c-name").value || "Mock Viewer",
        text,
      }),
    });
    showNotice(`Comment sent: ${text.slice(0, 80)}`, 2200);
  } catch (err) {
    showNotice(`Comment failed: ${err.message}`, 8000);
  }
}

function renderState(s) {
  if (!s) return;
  lastState = s;
  const stateLabel = s.killed ? "EMERGENCY" : s.paused ? "paused" : s.state;
  $("state").textContent = stateLabel;
  $("round").textContent = s.round_id ? String(s.round_id) : "--";
  const q = s.question;
  const r = s.state === "result" ? s.result : null;
  $("round-type").textContent =
    q && q.boss ? "BOSS ×2" : s.state === "question" ? "normal" : "—";
  $("category").textContent = q
    ? `${q.category_emoji || ""} ${q.category_label || q.category || ""}`.trim()
    : "--";
  $("answers").textContent = String(s.answers_count ?? 0);
  $("players").textContent = String(s.player_count ?? 0);
  const top = (s.leaderboard || [])[0];
  $("top").textContent = top ? `${top.nickname} · ${top.score}` : "--";
  $("correct").textContent = r
    ? `${r.correct_label} · ${r.correct_text}`
    : "hidden until reveal";
  const bridge = s.bridge || {};
  $("bridge").textContent = `${bridge.name || "?"}${
    bridge.connected ? " · connected" : " · offline"
  }${bridge.error ? " · " + String(bridge.error).slice(0, 40) : ""}`;
  $("mode").textContent = chatSource || "—";
  const hasTiles = Array.isArray(q?.option_images) && q.option_images.length > 0;
  $("question").textContent = q
    ? hasTiles
      ? `${q.prompt}\nVisual tiles on stream: !1 = A, !2 = B, !3 = C, !4 = D.`
      : `${q.prompt}  —  ${q.options.map((o, i) => `${i + 1}. ${o}`).join("  ·  ")}`
    : "Waiting for the quiz to start.";
  const boardEl = $("board");
  const board = s.leaderboard || [];
  boardEl.textContent = board.length
    ? board
        .map(
          (row) =>
            `${row.rank}. @${row.nickname} — ${row.score} pts · IQ: ${
              row.iq?.range || "—"
            } (${row.iq?.band || ""})`
        )
        .join("\n")
    : "No players yet.";
  if (s.last_notice) showNotice(s.last_notice, 0);
  $("last-update").textContent = `updated ${new Date().toLocaleTimeString()}`;
  document.body.classList.toggle("emergency", !!s.killed || s.state === "emergency");
}

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onopen = () => setConn("LINKED", true);
  ws.onmessage = (event) => {
    let msg;
    try {
      msg = JSON.parse(event.data);
    } catch {
      return;
    }
    if (msg.type === "hello") {
      setConn("LINKED", true);
      const bridgeName = msg.health?.bridge?.name || msg.config?.bridge_mode || "";
      chatSource = bridgeName === "mock" ? "MOCK (local test comments)" : bridgeName.toUpperCase();
      renderState(msg.state);
    } else if (msg.type === "state") {
      renderState(msg.state);
    } else if (msg.type === "notice") {
      showNotice(msg.text, 6000);
    } else if (msg.type === "kill") {
      showNotice(msg.text || "EMERGENCY STOP", 0);
      document.body.classList.add("emergency");
    }
  };
  ws.onclose = () => {
    setConn("RECONNECTING", false);
    if (reconnectTimer) clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(connect, 2000);
  };
  ws.onerror = () => setConn("LINK ERROR", false);
}

async function refreshHealth() {
  try {
    const h = await api("/api/health");
    const bridge = h.bridge || {};
    $("bridge").textContent = `${bridge.name || "?"}${
      bridge.connected ? " · connected" : " · offline"
    }${bridge.error ? " · " + String(bridge.error).slice(0, 40) : ""}`;
    if (bridge.name) {
      chatSource = bridge.name === "mock" ? "MOCK (local test comments)" : bridge.name.toUpperCase();
    }
    $("mode").textContent = chatSource || "—";
  } catch {
    $("bridge").textContent = "health error";
  }
}

async function refreshSpotifyStatus() {
  const statusEl = $("spotify-status");
  if (!statusEl) return;
  const connect = $("spotify-connect");
  const disconnect = $("spotify-disconnect");
  const nowEl = $("spotify-now");
  const cover = $("spotify-cover");
  try {
    const res = await fetch("/api/spotify/status", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    statusEl.classList.remove("ok", "warn");
    if (!data.enabled) {
      if (connect) connect.hidden = true;
      if (disconnect) disconnect.hidden = true;
      if (nowEl) nowEl.hidden = true;
      statusEl.textContent = "Spotify is disabled in config/show.yaml.";
      return;
    }
    if (!data.configured) {
      if (connect) connect.hidden = true;
      if (disconnect) disconnect.hidden = true;
      if (nowEl) nowEl.hidden = true;
      statusEl.textContent = `Set spotify.client_id in config/show.yaml. Redirect URI: ${data.redirect_uri}`;
      return;
    }
    if (connect) {
      connect.hidden = false;
      connect.textContent = data.connected ? "♫ Reconnect Spotify" : "♫ Connect Spotify";
    }
    if (disconnect) disconnect.hidden = !data.connected;
    if (!data.connected) {
      if (nowEl) nowEl.hidden = true;
      if (data.error) statusEl.classList.add("warn");
      const prefix = data.error ? `Last Spotify error: ${data.error} ` : "";
      statusEl.textContent = `${prefix}Not connected. Add this redirect URI in your Spotify app, then click Connect Spotify: ${data.redirect_uri}`;
      return;
    }

    const track = data.track;
    if (track && track.title) {
      if ($("spotify-track")) $("spotify-track").textContent = track.title;
      if ($("spotify-artist")) {
        $("spotify-artist").textContent = [track.artist, track.album]
          .filter(Boolean)
          .join(" · ");
      }
      if (cover) {
        if (track.cover) {
          cover.hidden = false;
          cover.onerror = () => {
            cover.hidden = true;
          };
          cover.src = track.cover;
          cover.alt = track.album ? `${track.album} cover` : "";
        } else {
          cover.onerror = null;
          cover.hidden = true;
          cover.removeAttribute("src");
        }
      }
      if (nowEl) nowEl.hidden = false;
    } else {
      if (nowEl) nowEl.hidden = true;
    }

    statusEl.classList.add(data.error ? "warn" : "ok");
    const playing = track && track.title
      ? `Playing: ${track.title}${track.artist ? ` — ${track.artist}` : ""}`
      : "Connected. Play a song in your Spotify app. The overlay shows a notification when the song changes.";
    statusEl.textContent = data.error ? `${playing} (last poll failed: ${data.error})` : playing;
  } catch (_) {
    statusEl.classList.remove("ok", "warn");
    statusEl.textContent = "Spotify status unavailable.";
  }
}

$("kill").addEventListener("click", killShow);
$("start").addEventListener("click", () => action("start"));
$("pause").addEventListener("click", () => action("pause"));
$("resume").addEventListener("click", () => action("resume"));
$("skip").addEventListener("click", () => action("skip"));
$("reset").addEventListener("click", () => {
  if (confirm("Reset the quiz, clear all session scores, and return to waiting?")) {
    action("reset");
  }
});

$("comment-form").addEventListener("submit", (event) => {
  event.preventDefault();
  sendComment($("c-text").value).then(() => {
    $("c-text").value = "";
  });
});

function quickAnswer(n) {
  const user = `quick_${Date.now()}_${Math.floor(Math.random() * 9999)}`;
  sendComment(`!${n}`, user, `Quick Player ${n}`);
}

document.querySelectorAll("[data-answer]").forEach((button) => {
  button.addEventListener("click", () => quickAnswer(button.dataset.answer));
});

$("token").value = token;
$("save-token").addEventListener("click", () => {
  token = $("token").value.trim();
  localStorage.setItem("zomi_control_token", token);
  showNotice(token ? "Token saved." : "Token cleared.", 2500);
  refreshHealth();
});
$("clear-token").addEventListener("click", () => {
  token = "";
  $("token").value = "";
  localStorage.removeItem("zomi_control_token");
  showNotice("Token cleared.", 2500);
});

$("spotify-disconnect")?.addEventListener("click", async () => {
  try {
    await api("/api/spotify/disconnect", { method: "POST" });
    showNotice("Spotify disconnected.", 3000);
    refreshSpotifyStatus();
  } catch (err) {
    showNotice(`Spotify disconnect failed: ${err.message}`, 7000);
  }
});

if (new URLSearchParams(location.search).has("spotify")) {
  const params = new URLSearchParams(location.search);
  params.delete("spotify");
  const qs = params.toString();
  history.replaceState(null, "", `${location.pathname}${qs ? `?${qs}` : ""}${location.hash}`);
}

document.addEventListener("keydown", (event) => {
  const tag = (event.target?.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || event.metaKey || event.ctrlKey || event.altKey) return;
  if (event.key.toLowerCase() === "k") {
    event.preventDefault();
    killShow();
  } else if (event.key.toLowerCase() === "s") {
    event.preventDefault();
    action("skip");
  } else if (event.key.toLowerCase() === "q") {
    event.preventDefault();
    $("c-text").focus();
  } else if (/^[1-4]$/.test(event.key)) {
    event.preventDefault();
    quickAnswer(event.key);
  }
});

connect();
refreshHealth();
refreshSpotifyStatus();
setInterval(refreshHealth, 5000);
setInterval(refreshSpotifyStatus, 5000);
