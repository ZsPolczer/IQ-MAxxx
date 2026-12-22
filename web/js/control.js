/* ZOMI // IQ MAXXING operator panel. */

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
  $("question").textContent = q
    ? `${q.prompt}  —  ${q.options.map((o, i) => `${i + 1}. ${o}`).join("  ·  ")}`
    : "Waiting for the quiz to start.";
  const boardEl = $("board");
  boardEl.style.whiteSpace = "pre-line";
  const board = s.leaderboard || [];
  boardEl.textContent = board.length
    ? board
        .map(
          (row) =>
            `${row.rank}. @${row.nickname} — ${row.score} pts · IQ ${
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
setInterval(refreshHealth, 5000);
