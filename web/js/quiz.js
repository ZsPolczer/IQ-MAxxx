/* ZOMI // IQ MAXXING overlay: reads quiz state from /ws and renders rounds. */

const $ = (id) => document.getElementById(id);
const app = $("app");

const RING_LEN = 2 * Math.PI * 42;

let CONFIG = null;
let HEALTH = null;
let STATE = null;
let ws = null;
let reconnectTimer = null;
let pingTimer = null;
let clockOffset = 0;
let roundSig = "";
let answerSig = "";
let boardSig = "";
let lastNoticeText = "";
let noticeTimer = null;

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function letterFor(index) {
  return "ABCD"[index] || "?";
}

function num(value, fallback) {
  const n = Number(value);
  return Number.isFinite(n) ? n : fallback;
}

function durationFor(stateName) {
  const timing = STATE?.timing || {};
  const quiz = CONFIG?.quiz || {};
  if (stateName === "question") return num(timing.question, num(quiz.question_seconds, 10));
  return num(timing.result, num(quiz.result_seconds, 6));
}

function setConn(text, ok) {
  const el = $("connection");
  el.textContent = text;
  el.classList.toggle("ok", !!ok);
}

function setNotice(text) {
  const el = $("notice");
  const value = String(text || "");
  el.textContent = value;
  el.classList.toggle("show", !!value);
  if (noticeTimer) clearTimeout(noticeTimer);
  if (value) {
    noticeTimer = setTimeout(() => {
      el.classList.remove("show");
    }, 3500);
  }
}

/* --------------------------------------------------------------- timer */
function tick() {
  const ring = $("timer-ring-fill");
  const ringBox = $("timer-ring");
  const label = $("timer");
  if (!STATE) return;
  let remaining = null;
  if (STATE.paused && STATE.remaining != null) {
    remaining = num(STATE.remaining, 0);
  } else if (
    STATE.deadline != null &&
    (STATE.state === "question" || STATE.state === "result")
  ) {
    remaining = num(STATE.deadline, 0) - (Date.now() / 1000 + clockOffset);
  }
  if (remaining == null) {
    label.textContent = "--";
    ring.style.strokeDashoffset = String(RING_LEN);
    ringBox.classList.remove("hot");
    return;
  }
  remaining = Math.max(0, remaining);
  const total = Math.max(0.1, durationFor(STATE.state));
  const frac = Math.max(0, Math.min(1, remaining / total));
  ring.style.strokeDashoffset = String(RING_LEN * (1 - frac));
  const text = String(Math.ceil(remaining));
  if (label.textContent !== text) label.textContent = text;
  ringBox.classList.toggle("hot", STATE.state === "question" && remaining <= 3.0);
}

/* ------------------------------------------------------------- question */
function renderQuestion(state) {
  const question = state.question;
  const result = state.state === "result" ? state.result : null;
  const sig = [
    state.state,
    state.round_id,
    question ? question.id : "",
    result ? result.correct_index : "x",
    result ? 1 : 0,
  ].join("|");
  if (sig === roundSig) return;
  roundSig = sig;

  const chip = $("category-chip");
  const boss = $("boss-chip");
  if (question) {
    chip.hidden = false;
    chip.style.setProperty("--cat", question.category_color || "#60a5fa");
    $("category-emoji").textContent = question.category_emoji || "🧠";
    $("category-label").textContent = question.category_label || question.category || "";
    $("prompt").textContent = question.prompt || "";
    if (question.image) {
      $("figure").innerHTML = question.image;
      $("figure").hidden = false;
    } else {
      $("figure").innerHTML = "";
      $("figure").hidden = true;
    }
    boss.hidden = !question.boss;
    if (question.boss) {
      $("boss-mult").textContent = String(num(CONFIG?.quiz?.boss_multiplier, 2));
    }
  } else {
    chip.hidden = true;
    $("prompt").textContent = state.killed ? "Quiz halted." : "Get ready...";
    $("figure").innerHTML = "";
    $("figure").hidden = true;
    boss.hidden = true;
  }

  const optionsEl = $("options");
  optionsEl.innerHTML = "";
  if (!question) return;
  (question.options || []).forEach((text, index) => {
    const cell = document.createElement("div");
    cell.className = "option";
    if (result) {
      cell.classList.add(index === result.correct_index ? "correct" : "dim");
    }
    const cmd = document.createElement("span");
    cmd.className = "opt-cmd";
    cmd.textContent = `!${index + 1}`;
    const letter = document.createElement("span");
    letter.className = "opt-letter";
    letter.textContent = letterFor(index);
    const label = document.createElement("span");
    label.className = "opt-text";
    label.textContent = text;
    cell.append(cmd, letter, label);
    optionsEl.appendChild(cell);
  });
}

/* -------------------------------------------------------------- answers */
function renderAnswers(state) {
  const recent = state.recent_answers || [];
  const sig = `${state.round_id}|${state.answers_count}|${recent
    .map((item) => item.nickname)
    .join(",")}`;
  if (sig === answerSig) return;
  answerSig = sig;

  $("answers-count").textContent = String(state.state === "waiting" ? 0 : num(state.answers_count, 0));
  const namesEl = $("answer-names");
  if (!recent.length) {
    namesEl.innerHTML = "Type <b>!1</b>–<b>!4</b> in chat to answer.";
  } else {
    namesEl.innerHTML = recent
      .map((item) => `<span class="answer-name">@${esc(item.nickname)}</span>`)
      .join("");
  }
  $("answer-strip").classList.toggle("locked", state.state !== "question");
}

/* --------------------------------------------------------------- result */
function renderResult(state) {
  const card = $("result-card");
  const result = state.state === "result" ? state.result : null;
  card.hidden = !result;
  if (!result) return;

  $("result-kicker").textContent = result.boss ? "⚡ BOSS ANSWER" : "CORRECT ANSWER";
  $("result-answer").textContent = `${result.correct_label} · ${result.correct_text}`;
  $("result-explain").textContent = result.explanation || "";

  const meta = result.answered
    ? `${result.answered} answers · ${result.correct_count} correct (${result.accuracy}%)`
    : "Nobody answered this round.";
  const awards = (result.awards || []).slice(0, 6);
  const parts = [`<span class="award-meta">${esc(meta)}</span>`];
  for (const award of awards) {
    const cls = award.correct ? "ok" : "no";
    const mark = award.correct ? "✓" : "✗";
    const pts = award.correct ? `+${num(award.points, 0)}` : "+0";
    parts.push(
      `<span class="award ${cls}">${mark} @${esc(award.nickname)} <b>${pts}</b></span>`
    );
  }
  const extra = num(result.award_total, result.answered || 0) - awards.length;
  if (extra > 0) parts.push(`<span class="award-more">+${extra} more</span>`);
  $("result-awards").innerHTML = parts.join("");
}

/* ---------------------------------------------------------- leaderboard */
function renderBoard(state) {
  const board = state.leaderboard || [];
  const alltime = state.alltime || [];
  const sig = JSON.stringify([
    board.map((row) => [row.handle, row.score, row.correct, row.wrong]),
    alltime.map((row) => [row.handle, row.score]),
  ]);
  if (sig === boardSig) return;
  boardSig = sig;

  const rowsEl = $("board-rows");
  if (!board.length) {
    rowsEl.innerHTML = '<div class="board-empty">No scores yet. Be the first on the board!</div>';
  } else {
    rowsEl.innerHTML = board
      .map((row) => {
        const iq = row.iq || {};
        const top = row.rank <= 3 ? ` top${row.rank}` : "";
        return (
          `<div class="board-row${top}">` +
          `<span class="rank">${row.rank}</span>` +
          `<span class="name">@${esc(row.nickname)}</span>` +
          `<span class="pts">${num(row.score, 0)}</span>` +
          `<span class="iq"><b>${esc(iq.range || "—")}</b>` +
          `<small>${esc(iq.band || "")}</small></span>` +
          `</div>`
        );
      })
      .join("");
  }

  const at = $("alltime");
  if (alltime.length) {
    at.hidden = false;
    at.innerHTML =
      '<span class="alltime-title">ALL-TIME</span>' +
      alltime
        .map(
          (row) =>
            `<span class="alltime-row">#${row.rank} @${esc(row.nickname)} <b>${num(
              row.score,
              0
            )}</b></span>`
        )
        .join("");
  } else {
    at.hidden = true;
    at.innerHTML = "";
  }
}

/* ----------------------------------------------------------- apply state */
function applyState(state) {
  if (!state) return;
  STATE = state;
  if (typeof state.now === "number") clockOffset = state.now - Date.now() / 1000;

  app.dataset.state = state.state || "waiting";
  app.dataset.phase = state.phase || "";

  const pill = $("status-pill");
  let label = "WAITING";
  let kind = state.state || "waiting";
  if (state.killed) {
    label = "SAFE MODE";
    kind = "danger";
  } else if (state.paused) {
    label = "PAUSED";
  } else if (state.state === "question") {
    label = "LIVE";
  } else if (state.state === "result") {
    label = "ANSWER";
  }
  pill.textContent = label;
  pill.dataset.kind = kind;
  $("round-id").textContent = state.round_id ? `#${state.round_id}` : "--";
  $("player-count").textContent = String(num(state.player_count, 0));

  const overlay = $("emergency-overlay");
  overlay.classList.toggle("show", !!state.killed);
  overlay.setAttribute("aria-hidden", state.killed ? "false" : "true");

  renderQuestion(state);
  renderAnswers(state);
  renderResult(state);
  renderBoard(state);

  if (state.last_notice && state.last_notice !== lastNoticeText) {
    lastNoticeText = state.last_notice;
    setNotice(state.last_notice);
  }
}

/* ------------------------------------------------------------- websocket */
function stopPing() {
  if (pingTimer) clearInterval(pingTimer);
  pingTimer = null;
}

function startPing() {
  stopPing();
  pingTimer = setInterval(() => {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send("ping");
  }, 20000);
}

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onopen = () => {
    setConn("LINKED", true);
    startPing();
  };
  ws.onmessage = (event) => {
    let msg;
    try {
      msg = JSON.parse(event.data);
    } catch {
      return;
    }
    if (msg.type === "hello") {
      CONFIG = msg.config || {};
      HEALTH = msg.health || {};
      const bridgeName = HEALTH.bridge?.name || "";
      $("mock-banner").hidden = !(bridgeName === "mock" || HEALTH.mock_mode);
      applyState(msg.state);
    } else if (msg.type === "state") {
      applyState(msg.state);
    } else if (msg.type === "notice") {
      setNotice(msg.text);
    } else if (msg.type === "kill") {
      setNotice(msg.text || "EMERGENCY STOP");
      app.dataset.state = "emergency";
    }
  };
  ws.onclose = () => {
    setConn("RECONNECTING", false);
    stopPing();
    if (reconnectTimer) clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(connect, 2000);
  };
  ws.onerror = () => setConn("LINK ERROR", false);
}

setInterval(tick, 100);
tick();
connect();
