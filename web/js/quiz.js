/* IQ MOG overlay: reads quiz state from /ws and renders rounds. */

const $ = (id) => document.getElementById(id);
const app = $("app");

const STAGE_W = 1080;
const STAGE_H = 1920;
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
let resultSig = "";
let answerShownCount = 0;
let lastNoticeText = "";
let firstState = true;
let noticeTimer = null;
let fxToken = 0;
let spotifyKey = "";
let spotifyHideTimer = null;
let spotifyLeaveTimer = null;

/* Keep the 1080x1920 (9:16) stage centered and whole on any screen. */
function fitStage() {
  const scale = Math.min(
    Math.max(0.1, window.innerWidth / STAGE_W),
    Math.max(0.1, window.innerHeight / STAGE_H)
  );
  app.style.transform = `scale(${scale})`;
}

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

function retrigger(el, className) {
  if (!el) return;
  el.classList.remove(className);
  void el.offsetWidth;
  el.classList.add(className);
}

function num(value, fallback) {
  const n = Number(value);
  return Number.isFinite(n) ? n : fallback;
}

function durationFor(stateName) {
  const timing = STATE?.timing || {};
  const quiz = CONFIG?.quiz || {};
  if (stateName === "question") return num(timing.question, num(quiz.question_seconds, 20));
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
    label.classList.remove("tick");
    ring.style.strokeDashoffset = String(RING_LEN);
    ringBox.classList.remove("hot");
    return;
  }
  remaining = Math.max(0, remaining);
  const total = Math.max(0.1, durationFor(STATE.state));
  const frac = Math.max(0, Math.min(1, remaining / total));
  ring.style.strokeDashoffset = String(RING_LEN * (1 - frac));
  const text = String(Math.ceil(remaining));
  const running = STATE.state === "question" && !STATE.paused;
  const hot = running && remaining <= 4.0;
  if (label.textContent !== text) {
    label.textContent = text;
    if (running && !hot && text !== "0") retrigger(label, "tick");
  }
  if (hot) label.classList.remove("tick");
  ringBox.classList.toggle("hot", hot);
}

/* ------------------------------------------------------------- question */
function setPrompt(text) {
  const el = $("prompt");
  const value = text || "";
  el.textContent = value;
  el.classList.toggle("long", value.length > 56 && value.length <= 100);
  el.classList.toggle("xlong", value.length > 100);
}

function renderQuestion(state) {
  const question = state.question;
  const result = state.state === "result" ? state.result : null;
  const optionImages =
    question && Array.isArray(question.option_images) ? question.option_images : [];
  const sig = [
    state.state,
    state.round_id,
    question ? question.id : "",
    optionImages.length,
    result ? result.correct_index : "x",
    result ? 1 : 0,
  ].join("|");
  if (sig === roundSig) return;
  const freshQuestion = state.state === "question" && !!question;
  roundSig = sig;

  const card = $("question-card");
  card.classList.remove("round-enter");
  if (freshQuestion) {
    void card.offsetWidth;
    card.classList.add("round-enter");
  }
  const figure = $("figure");
  const optionsEl = $("options");
  const chip = $("category-chip");
  const boss = $("boss-chip");

  card.classList.toggle("matrix-mode", optionImages.length > 0);
  optionsEl.classList.toggle("image-options", optionImages.length > 0);
  figure.classList.toggle("matrix-figure", optionImages.length > 0);
  card.style.setProperty("--accent", (question && question.category_color) || "#60a5fa");

  if (question) {
    chip.hidden = false;
    chip.style.setProperty("--cat", question.category_color || "#60a5fa");
    $("category-emoji").textContent = question.category_emoji || "🧠";
    $("category-label").textContent = question.category_label || question.category || "";
    setPrompt(question.prompt || "");
    if (question.image) {
      figure.innerHTML = question.image;
      figure.hidden = false;
    } else {
      figure.innerHTML = "";
      figure.hidden = true;
    }
    boss.hidden = !question.boss;
    if (question.boss) {
      $("boss-mult").textContent = String(num(CONFIG?.quiz?.boss_multiplier, 2));
    }
  } else {
    chip.hidden = true;
    setPrompt(state.killed ? "Quiz halted." : state.paused ? "Paused by host." : "Get ready...");
    figure.innerHTML = "";
    figure.hidden = true;
    boss.hidden = true;
  }

  optionsEl.innerHTML = "";
  if (!question) return;
  (question.options || []).forEach((text, index) => {
    const cell = document.createElement("div");
    cell.className = "option";
    cell.style.setProperty("--i", String(index));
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

    if (optionImages.length) {
      cell.classList.add("option-img");
      const head = document.createElement("div");
      head.className = "opt-head";
      head.append(cmd, letter);
      const visual = document.createElement("div");
      visual.className = "opt-visual";
      visual.innerHTML = optionImages[index] || "";
      cell.append(head, visual, label);
    } else {
      cell.append(cmd, letter, label);
    }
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

  const shownCount = state.state === "waiting" ? 0 : num(state.answers_count, 0);
  const prevCount = answerShownCount;
  answerShownCount = shownCount;
  $("answers-count").textContent = String(shownCount);
  if (!firstState && state.state === "question" && shownCount > prevCount) {
    retrigger($("answers-count").parentElement, "pop");
    retrigger($("answer-strip"), "flash");
  }
  const namesEl = $("answer-names");
  if (!recent.length) {
    namesEl.innerHTML = "Type <b>!1</b>–<b>!4</b> or <b>!a</b>–<b>!d</b> in chat to answer.";
  } else {
    namesEl.innerHTML = recent
      .slice(-6)
      .reverse()
      .map((item) => `<span class="answer-name">@${esc(item.nickname)}</span>`)
      .join("");
  }
  $("answer-strip").classList.toggle("locked", state.state !== "question");
}

/* --------------------------------------------------------------- result */
function celebrateResult(result) {
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const layer = $("fx-layer");
  if (!layer) return;

  const colors = ["#fbbf24", "#fb923c", "#f472b6", "#a855f7", "#22d3ee", "#34d399", "#ffffff", "#818cf8"];
  const random = (min, max) => min + Math.random() * (max - min);
  const origins = [
    { x: 540, y: 360, dxMin: -330, dxMax: 330, upMin: 150, upMax: 320, dyMin: 360, dyMax: 720 },
    { x: 70, y: 500, dxMin: 120, dxMax: 430, upMin: 180, upMax: 330, dyMin: 260, dyMax: 620 },
    { x: 1010, y: 500, dxMin: -430, dxMax: -120, upMin: 180, upMax: 330, dyMin: 260, dyMax: 620 },
  ];
  const perOrigin = result.boss ? 22 : result.answered ? 18 : 9;
  const frag = document.createDocumentFragment();
  const token = ++fxToken;
  layer.replaceChildren();

  for (const origin of origins) {
    for (let i = 0; i < perOrigin; i++) {
      const piece = document.createElement("i");
      piece.className = "confetti";
      const shape = Math.random();
      let w = Math.round(random(7, 14));
      let h = Math.round(random(12, 24));
      let r = "2px";
      if (shape < 0.28) {
        w = Math.round(random(8, 13));
        h = w;
        r = "50%";
      } else if (shape > 0.72) {
        w = Math.round(random(5, 8));
        h = Math.round(random(22, 34));
        r = "999px";
      }
      const dx = random(origin.dxMin, origin.dxMax);
      const rot = (Math.random() < 0.5 ? 1 : -1) * random(420, 860);
      piece.style.left = `${origin.x}px`;
      piece.style.top = `${origin.y}px`;
      piece.style.setProperty("--w", `${w}px`);
      piece.style.setProperty("--h", `${h}px`);
      piece.style.setProperty("--r", r);
      piece.style.setProperty("--c", colors[Math.floor(Math.random() * colors.length)]);
      piece.style.setProperty("--dx", `${dx.toFixed(1)}px`);
      piece.style.setProperty("--mx", `${(dx * 0.62).toFixed(1)}px`);
      piece.style.setProperty("--up", `${(-random(origin.upMin, origin.upMax)).toFixed(1)}px`);
      piece.style.setProperty("--dy", `${random(origin.dyMin, origin.dyMax).toFixed(1)}px`);
      piece.style.setProperty("--rot1", `${(rot * 0.42).toFixed(0)}deg`);
      piece.style.setProperty("--rot2", `${rot.toFixed(0)}deg`);
      piece.style.setProperty("--dur", `${random(1.45, 2.25).toFixed(2)}s`);
      piece.style.setProperty("--delay", `${random(0, 0.18).toFixed(2)}s`);
      frag.appendChild(piece);
    }
  }
  layer.appendChild(frag);

  window.setTimeout(() => {
    if (fxToken === token) layer.replaceChildren();
  }, 2800);
}

function renderResult(state) {
  const card = $("result-card");
  const visual = $("result-visual");
  const result = state.state === "result" ? state.result : null;
  if (!result) {
    resultSig = "";
    card.hidden = true;
    card.classList.remove("result-enter");
    visual.innerHTML = "";
    visual.hidden = true;
    return;
  }

  const sig = [
    state.round_id,
    result.correct_index,
    result.correct_text || result.correct_label || "",
    result.answered || 0,
    result.boss ? 1 : 0,
  ].join("|");
  const fresh = sig !== resultSig;
  resultSig = sig;
  card.hidden = false;
  if (fresh) {
    retrigger(card, "result-enter");
    if (!firstState) celebrateResult(result);
  }

  $("result-kicker").textContent = result.boss ? "⚡ BOSS ANSWER" : "CORRECT ANSWER";
  if (result.correct_image) {
    visual.innerHTML = result.correct_image;
    visual.hidden = false;
    $("result-answer").textContent = `${result.correct_label} · Correct tile`;
  } else {
    visual.innerHTML = "";
    visual.hidden = true;
    $("result-answer").textContent = `${result.correct_label} · ${result.correct_text}`;
  }
  $("result-explain").textContent = result.explanation || "";

  const meta = result.answered
    ? `${result.answered} answers · ${result.correct_count} correct (${result.accuracy}%)`
    : "Nobody answered this round.";
  const awards = (result.awards || []).slice(0, 5);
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
    rowsEl.innerHTML =
      '<div class="board-empty">' +
      '<span class="board-empty-icon">🎯</span>' +
      "<b>No scores yet</b>" +
      "<small>Answer with !1–!4 or !a–!d in chat to get on the board.</small>" +
      "</div>";
  } else {
    rowsEl.innerHTML = board
      .map((row, index) => {
        const iq = row.iq || {};
        const top = row.rank <= 3 ? ` top${row.rank}` : "";
        const tierKey = {
          Average: "average",
          Superior: "superior",
          Gifted: "gifted",
          Genius: "genius",
        }[iq.band] || "warmup";
        const rank =
          row.rank === 1 ? "🥇" : row.rank === 2 ? "🥈" : row.rank === 3 ? "🥉" : row.rank;
        const band = `${iq.icon ? `${iq.icon} ` : ""}${iq.band || ""}`.trim();
        return (
          `<div class="board-row${top} tier-${tierKey}" style="--i:${index}">` +
          `<span class="rank">${rank}</span>` +
          `<span class="name">@${esc(row.nickname)}</span>` +
          `<span class="pts">${num(row.score, 0)}</span>` +
          `<span class="iq"><em class="iq-label">IQ:</em><b>${esc(iq.range || "—")}</b>` +
          `<small class="tier-tag">${esc(band)}</small></span>` +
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

/* --------------------------------------------------------------- spotify */
function renderSpotify(track) {
  const title = track && String(track.title || "").trim();
  const key = title ? `${track.id || ""}:${title}:${track.artist || ""}` : "";
  if (key === spotifyKey) return;
  spotifyKey = key;
  if (!key) return;

  const el = $("now-playing");
  if (!el) return;
  const cover = $("now-playing-cover");
  const coverUrl = String(track.cover || "").trim();
  if (cover) {
    if (coverUrl) {
      cover.hidden = false;
      cover.onerror = () => {
        cover.hidden = true;
      };
      cover.src = coverUrl;
      cover.alt = track.album ? `${track.album} cover` : "";
    } else {
      cover.onerror = null;
      cover.removeAttribute("src");
      cover.alt = "";
      cover.hidden = true;
    }
  }

  $("now-playing-kicker").textContent = "SPOTIFY · NOW PLAYING";
  $("now-playing-title").textContent = title;
  $("now-playing-meta").textContent = [track.artist, track.album]
    .filter(Boolean)
    .join(" · ");

  if (spotifyHideTimer) clearTimeout(spotifyHideTimer);
  if (spotifyLeaveTimer) clearTimeout(spotifyLeaveTimer);
  el.hidden = false;
  el.classList.remove("show", "leaving");
  void el.offsetWidth;
  el.classList.add("show");

  spotifyHideTimer = setTimeout(() => {
    el.classList.remove("show");
    el.classList.add("leaving");
    spotifyLeaveTimer = setTimeout(() => {
      el.classList.remove("leaving");
      el.hidden = true;
    }, 480);
  }, 9000);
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
    kind = "paused";
  } else if (state.state === "question") {
    label = "LIVE";
    kind = "question";
  } else if (state.state === "result") {
    label = "ANSWER";
    kind = "result";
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
  renderSpotify(state.spotify || null);

  if (firstState) {
    // Do not replay an old notice when the overlay reloads.
    firstState = false;
    lastNoticeText = state.last_notice || "";
  } else if (state.last_notice && state.last_notice !== lastNoticeText) {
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
    } else if (msg.type === "spotify") {
      renderSpotify(msg.track || null);
    } else if (msg.type === "notice") {
      lastNoticeText = msg.text || "";
      setNotice(msg.text);
    } else if (msg.type === "kill") {
      lastNoticeText = msg.text || "EMERGENCY STOP";
      setNotice(lastNoticeText);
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

window.addEventListener("resize", fitStage);
fitStage();
setInterval(tick, 100);
tick();
connect();
