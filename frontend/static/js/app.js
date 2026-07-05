/**
 * frontend/static/js/app.js
 * ──────────────────────────
 * Client-side logic for the AI Interview Simulator SPA.
 *
 * Sections:
 *   1. State
 *   2. Navigation
 *   3. API helpers
 *   4. Home view
 *   5. Interview flow (setup → Q&A → feedback → complete)
 *   6. History view
 *   7. Progress view
 *   8. Voice recording
 *   9. UI helpers (loading, toast, score bars)
 */

"use strict";

// ── 1. State ────────────────────────────────────
const state = {
  interviewId:    null,
  questions:      [],
  currentIndex:   0,
  lastAnswerId:   null,
  inputMode:      "text",    // "text" | "voice"
  isRecording:    false,
  mediaRecorder:  null,
  audioChunks:    [],
  progressChart:  null,
};

const API = "/api/v1";

// ── 2. Navigation ───────────────────────────────
function showView(name) {
  document.querySelectorAll(".view").forEach(v => v.classList.remove("active"));
  document.querySelectorAll(".nav-btn").forEach(b => b.classList.remove("active"));
  document.getElementById(`view-${name}`).classList.add("active");
  document.querySelector(`[data-view="${name}"]`).classList.add("active");

  if (name === "history")  loadHistory();
  if (name === "progress") loadProgress();
  if (name === "home")     loadHomeStats();
}

document.querySelectorAll(".nav-btn").forEach(btn => {
  btn.addEventListener("click", () => showView(btn.dataset.view));
});

// ── 3. API helpers ──────────────────────────────
async function apiFetch(path, options = {}) {
  const res = await fetch(`${API}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Unknown error" }));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

// ── 4. Home stats ────────────────────────────────
async function loadHomeStats() {
  try {
    const stats = await apiFetch("/history/stats");
    document.getElementById("stat-sessions").textContent = stats.total_sessions ?? "0";
    document.getElementById("stat-avg").textContent      = stats.avg_score != null ? stats.avg_score.toFixed(1) : "–";
    document.getElementById("stat-answers").textContent  = stats.total_answers ?? "0";
  } catch (_) { /* silent */ }
}

// ── 5. Interview flow ────────────────────────────

// 5a. Setup → start session
async function startInterview() {
  const title  = document.getElementById("iv-title").value.trim() || "Practice Interview";
  const domain = document.getElementById("iv-domain").value;
  const count  = parseInt(document.getElementById("iv-count").value, 10) || 5;

  showLoading("Starting interview…");
  try {
    const iv = await apiFetch("/interviews", {
      method: "POST",
      body: JSON.stringify({ title, domain }),
    });
    state.interviewId  = iv.id;

    const qs = await apiFetch(`/interviews/${iv.id}/questions?count=${count}`);
    state.questions    = qs;
    state.currentIndex = 0;

    hideLoading();
    showStep("qa");
    document.getElementById("qa-domain-badge").textContent = domain;
    showCurrentQuestion();

  } catch (e) {
    hideLoading();
    showToast(e.message, true);
  }
}

// 5b. Display current question
function showCurrentQuestion() {
  const q = state.questions[state.currentIndex];
  if (!q) { finishInterview(); return; }

  document.getElementById("qa-q-num").textContent  = `Q${state.currentIndex + 1}`;
  document.getElementById("qa-q-text").textContent = q.text;
  document.getElementById("qa-progress").textContent =
    `${state.currentIndex + 1} of ${state.questions.length}`;

  // Reset inputs
  document.getElementById("answer-text").value = "";
  document.getElementById("word-counter").textContent = "0 words";
  document.getElementById("transcript-box").style.display = "none";
  document.getElementById("transcript-text").textContent = "";
  stopRecording();
}

// 5c. Submit current answer
async function submitAnswer() {
  const q = state.questions[state.currentIndex];
  let answerText = "";

  if (state.inputMode === "text") {
    answerText = document.getElementById("answer-text").value.trim();
    if (!answerText) { showToast("Please type your answer first.", true); return; }

    showLoading("Evaluating your answer…");
    try {
      const ans = await apiFetch("/answers", {
        method: "POST",
        body: JSON.stringify({
          interview_id: state.interviewId,
          question_id:  q.id,
          answer_text:  answerText,
          input_mode:   "text",
        }),
      });
      state.lastAnswerId = ans.id;
    } catch (e) {
      hideLoading();
      showToast(e.message, true);
      return;
    }

  } else {
    // Voice: submit audio blob
    if (!state.audioChunks.length) {
      showToast("Please record your answer first.", true);
      return;
    }
    const blob     = new Blob(state.audioChunks, { type: "audio/webm" });
    const formData = new FormData();
    formData.append("interview_id", state.interviewId);
    formData.append("question_id",  q.id);
    formData.append("audio_file",   blob, "answer.webm");

    showLoading("Transcribing & evaluating…");
    try {
      const res = await fetch(`${API}/answers/voice`, { method: "POST", body: formData });
      if (!res.ok) { const e = await res.json(); throw new Error(e.detail); }
      const ans = await res.json();
      state.lastAnswerId = ans.id;
    } catch (e) {
      hideLoading();
      showToast(e.message, true);
      return;
    }
  }

  // Fetch full feedback
  try {
    const fb = await apiFetch(`/feedback/answer/${state.lastAnswerId}`);
    hideLoading();
    showFeedback(fb);
  } catch (e) {
    hideLoading();
    showToast("Answer saved, but feedback failed to load.", true);
    showFeedback(null);
  }
}

// 5d. Skip question
function skipQuestion() {
  state.currentIndex++;
  showCurrentQuestion();
}

// 5e. Display per-answer feedback
function showFeedback(fb) {
  showStep("feedback");

  if (!fb || !fb.evaluation) {
    document.getElementById("fb-score").textContent = "–";
    document.getElementById("fb-grade").textContent = "–";
    return;
  }

  const ev  = fb.evaluation;
  const beh = fb.behavioral;

  document.getElementById("fb-score").textContent = ev.score.toFixed(1);
  document.getElementById("fb-grade").textContent = ev.grade;

  setBar("bar-tech",  "val-tech",  ev.technical_accuracy);
  setBar("bar-clar",  "val-clar",  ev.clarity);
  setBar("bar-depth", "val-depth", ev.depth);
  setBar("bar-comp",  "val-comp",  ev.completeness);

  // Strengths / Weaknesses
  const sl = document.getElementById("fb-strengths");
  const wl = document.getElementById("fb-weaknesses");
  sl.innerHTML = (ev.strengths || []).map(s => `<li>${s}</li>`).join("") || "<li>N/A</li>";
  wl.innerHTML = (ev.weaknesses || []).map(w => `<li>${w}</li>`).join("") || "<li>N/A</li>";

  document.getElementById("fb-improvement").textContent = ev.improvement || "—";

  // Behavioral
  if (beh) {
    document.getElementById("beh-words").textContent   = beh.word_count;
    document.getElementById("beh-wpm").textContent     = beh.words_per_minute.toFixed(0);
    document.getElementById("beh-fillers").textContent = `${beh.filler_count} (${(beh.filler_ratio * 100).toFixed(1)}%)`;
    document.getElementById("beh-conf").textContent    = beh.confidence_est.toFixed(1) + " / 10";
  }

  // Update "Next Question" button
  const isLast = state.currentIndex >= state.questions.length - 1;
  const nextBtn = document.getElementById("next-q-btn");
  nextBtn.textContent = isLast ? "Finish Interview" : "Next Question →";
}

// 5f. Advance to next question or finish
async function nextQuestion() {
  state.currentIndex++;
  if (state.currentIndex >= state.questions.length) {
    finishInterview();
  } else {
    showStep("qa");
    showCurrentQuestion();
  }
}

// 5g. Complete interview and show summary
async function finishInterview() {
  showLoading("Calculating final score…");
  try {
    const iv = await apiFetch(`/interviews/${state.interviewId}/complete`, { method: "PATCH" });
    const fb = await apiFetch(`/feedback/interview/${state.interviewId}`);
    hideLoading();

    document.getElementById("final-score").textContent = iv.total_score?.toFixed(1) ?? "–";
    document.getElementById("final-grade").textContent = iv.grade ?? "–";
    document.getElementById("final-summary").textContent =
      `You completed ${fb.total_answers} question(s). ${
        fb.top_strengths?.length ? "Key strength: " + fb.top_strengths[0] + "." : ""
      }`;

    showStep("complete");
  } catch (e) {
    hideLoading();
    showToast(e.message, true);
    showStep("complete");
  }
}

function endInterview() {
  if (confirm("End interview session? Progress will be saved.")) {
    finishInterview();
  }
}

function startNew() {
  state.interviewId  = null;
  state.questions    = [];
  state.currentIndex = 0;
  showStep("setup");
  showView("interview");
}

// ── 6. History view ──────────────────────────────
async function loadHistory() {
  const container = document.getElementById("history-list");
  container.innerHTML = "<p class='empty-msg'>Loading…</p>";
  try {
    const data = await apiFetch("/history");
    if (!data.interviews.length) {
      container.innerHTML = "<p class='empty-msg'>No completed interviews yet. Start one!</p>";
      return;
    }
    container.innerHTML = data.interviews.map(iv => `
      <div class="history-item" onclick="viewInterviewFeedback(${iv.id})">
        <div>
          <div class="hi-title">${iv.title}</div>
          <div class="hi-meta">
            ${iv.domain} &nbsp;·&nbsp;
            ${iv.answer_count} questions &nbsp;·&nbsp;
            ${iv.completed_at ? new Date(iv.completed_at).toLocaleDateString() : ""}
          </div>
        </div>
        <div style="text-align:right">
          <div class="hi-score">${iv.total_score?.toFixed(1) ?? "–"}</div>
          <div class="hi-grade">${iv.grade ?? ""}</div>
        </div>
      </div>
    `).join("");
  } catch (e) {
    container.innerHTML = `<p class='empty-msg'>Error: ${e.message}</p>`;
  }
}

async function viewInterviewFeedback(id) {
  // For now, just show a toast. Full detail page is a future enhancement.
  try {
    const fb = await apiFetch(`/feedback/interview/${id}`);
    showToast(`Session score: ${fb.avg_score?.toFixed(1)} (${fb.grade})`);
  } catch (e) {
    showToast(e.message, true);
  }
}

// ── 7. Progress view ─────────────────────────────
async function loadProgress() {
  try {
    const data = await apiFetch("/history/progress");

    document.getElementById("prog-sessions").textContent = data.sessions_count ?? 0;
    document.getElementById("prog-avg").textContent      = data.avg_score != null ? data.avg_score.toFixed(1) : "–";
    document.getElementById("prog-best").textContent     = data.best_score != null ? data.best_score.toFixed(1) : "–";
    document.getElementById("prog-trend").textContent    = capitalize(data.trend ?? "–");

    if (!data.scores || data.scores.length < 2) {
      document.getElementById("no-progress-msg").style.display = "block";
      return;
    }
    document.getElementById("no-progress-msg").style.display = "none";

    // Render chart
    const labels = data.scores.map((s, i) => `S${i + 1}`);
    const values = data.scores.map(s => s.score);

    const ctx = document.getElementById("progress-chart").getContext("2d");
    if (state.progressChart) state.progressChart.destroy();

    state.progressChart = new Chart(ctx, {
      type: "line",
      data: {
        labels,
        datasets: [{
          label: "Score",
          data: values,
          borderColor: "#6366f1",
          backgroundColor: "rgba(99,102,241,0.15)",
          borderWidth: 2,
          pointRadius: 5,
          pointBackgroundColor: "#6366f1",
          tension: 0.3,
          fill: true,
        }],
      },
      options: {
        responsive: true,
        scales: {
          y: {
            min: 0, max: 10,
            grid: { color: "#2d3350" },
            ticks: { color: "#8892aa" },
          },
          x: {
            grid: { color: "#2d3350" },
            ticks: { color: "#8892aa" },
          },
        },
        plugins: {
          legend: { labels: { color: "#e2e8f0" } },
        },
      },
    });

  } catch (e) {
    console.error("Progress load error:", e);
  }
}

// ── 8. Voice recording ───────────────────────────
function setInputMode(mode) {
  state.inputMode = mode;
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
  document.querySelector(`[data-mode="${mode}"]`).classList.add("active");
  document.querySelectorAll(".input-panel").forEach(p => p.classList.remove("active"));
  document.getElementById(`input-${mode}`).classList.add("active");
}

async function toggleRecording() {
  if (state.isRecording) {
    stopRecording();
  } else {
    await startRecording();
  }
}

async function startRecording() {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    state.audioChunks  = [];
    state.mediaRecorder = new MediaRecorder(stream);

    state.mediaRecorder.ondataavailable = e => {
      if (e.data.size > 0) state.audioChunks.push(e.data);
    };

    state.mediaRecorder.onstop = () => {
      // Transcription happens on submit
    };

    state.mediaRecorder.start(200);
    state.isRecording = true;

    const btn = document.getElementById("record-btn");
    btn.classList.add("recording");
    btn.innerHTML = "<span class='record-icon'>⏹</span> Stop Recording";
    document.getElementById("voice-status").textContent = "🔴 Recording…";

  } catch (e) {
    showToast("Microphone access denied. Please allow microphone.", true);
  }
}

function stopRecording() {
  if (state.mediaRecorder && state.isRecording) {
    state.mediaRecorder.stop();
    state.mediaRecorder.stream.getTracks().forEach(t => t.stop());
  }
  state.isRecording = false;
  const btn = document.getElementById("record-btn");
  btn.classList.remove("recording");
  btn.innerHTML = "<span class='record-icon'>⏺</span> Start Recording";

  const status = document.getElementById("voice-status");
  if (state.audioChunks.length > 0) {
    status.textContent = "✅ Recording saved – click Submit to evaluate.";
  } else {
    status.textContent = "Click to start recording";
  }
}

// ── 9. UI helpers ────────────────────────────────
function showStep(name) {
  document.querySelectorAll(".step").forEach(s => s.classList.remove("active"));
  document.getElementById(`step-${name}`).classList.add("active");
}

function setBar(barId, valId, score) {
  const bar = document.getElementById(barId);
  const val = document.getElementById(valId);
  const pct = (score / 10) * 100;
  bar.style.width = `${pct}%`;
  val.textContent = score.toFixed(1);

  // Colour the bar by score
  if (score >= 8)      bar.style.background = "linear-gradient(90deg,#22c55e,#4ade80)";
  else if (score >= 6) bar.style.background = "linear-gradient(90deg,#f59e0b,#fbbf24)";
  else                 bar.style.background = "linear-gradient(90deg,#ef4444,#f87171)";
}

function showLoading(text = "Processing…") {
  document.getElementById("loading-text").textContent = text;
  document.getElementById("loading-overlay").style.display = "flex";
}

function hideLoading() {
  document.getElementById("loading-overlay").style.display = "none";
}

function showToast(msg, isError = false) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.className   = `toast ${isError ? "error" : ""} show`;
  setTimeout(() => t.classList.remove("show"), 3500);
}

function capitalize(s) {
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : s;
}

// Word counter for text input
document.getElementById("answer-text")?.addEventListener("input", function () {
  const count = this.value.trim().split(/\s+/).filter(Boolean).length;
  document.getElementById("word-counter").textContent = `${count} word${count !== 1 ? "s" : ""}`;
});

// ── Init ─────────────────────────────────────────
loadHomeStats();
