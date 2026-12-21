const MAX_POINTS = 30;
const ARC_LEN = 188.5;

const history = {
  dl: Array(MAX_POINTS).fill(0),
  ul: Array(MAX_POINTS).fill(0),
  ping: Array(MAX_POINTS).fill(0),
};

const els = {
  ifaceBadge: document.getElementById("ifaceBadge"),
  statePill: document.getElementById("statePill"),
  stateText: document.getElementById("stateText"),
  dlSpeed: document.getElementById("dlSpeed"),
  ulSpeed: document.getElementById("ulSpeed"),
  pingVal: document.getElementById("pingVal"),
  lossVal: document.getElementById("lossVal"),
  bandChip: document.getElementById("bandChip"),
  mockChip: document.getElementById("mockChip"),
  rsrpVal: document.getElementById("rsrpVal"),
  sinrVal: document.getElementById("sinrVal"),
  rsrpArc: document.getElementById("rsrpArc"),
  sinrArc: document.getElementById("sinrArc"),
  autoToggle: document.getElementById("autoToggle"),
  priorityToggle: document.getElementById("priorityToggle"),
  boostBtn: document.getElementById("boostBtn"),
  boostText: document.getElementById("boostText"),
  activeProfileBadge: document.getElementById("activeProfileBadge"),
  profileButtons: document.getElementById("profileButtons"),
  profileDesc: document.getElementById("profileDesc"),
  trayBtn: document.getElementById("trayBtn"),
  exitBtn: document.getElementById("exitBtn"),
  aiOpenBtn: document.getElementById("aiOpenBtn"),
  aiCloseBtn: document.getElementById("aiCloseBtn"),
  aiDrawer: document.getElementById("aiDrawer"),
  aiModeBadge: document.getElementById("aiModeBadge"),
  aiQuickChips: document.getElementById("aiQuickChips"),
  aiMessages: document.getElementById("aiMessages"),
  aiForm: document.getElementById("aiForm"),
  aiInput: document.getElementById("aiInput"),
  aiSendBtn: document.getElementById("aiSendBtn"),
  dnsVal: document.getElementById("dnsVal"),
  mtuVal: document.getElementById("mtuVal"),
  pausedVal: document.getElementById("pausedVal"),
  lastActionVal: document.getElementById("lastActionVal"),
  eventList: document.getElementById("eventList"),
  canvas: document.getElementById("trafficChart"),
};

function clamp(val, min, max) {
  return Math.max(min, Math.min(max, val));
}

function updateGauge(arcEl, value, min, max) {
  if (value === null || value === undefined) {
    arcEl.style.strokeDashoffset = ARC_LEN;
    arcEl.style.stroke = "#64748b";
    return;
  }
  const pct = clamp((value - min) / (max - min), 0, 1);
  arcEl.style.strokeDashoffset = ARC_LEN * (1 - pct);
  if (pct >= 0.6) {
    arcEl.style.stroke = "#22c55e";
  } else if (pct >= 0.3) {
    arcEl.style.stroke = "#f59e0b";
  } else {
    arcEl.style.stroke = "#ef4444";
  }
}

function drawChart() {
  const ctx = els.canvas.getContext("2d");
  const w = els.canvas.width;
  const h = els.canvas.height;
  ctx.clearRect(0, 0, w, h);

  // Subtle horizontal grid
  ctx.strokeStyle = "rgba(148, 163, 184, 0.1)";
  ctx.lineWidth = 1;
  for (let i = 1; i <= 3; i++) {
    const y = (h / 4) * i;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
    ctx.stroke();
  }

  const maxSpeed = Math.max(5, ...history.dl, ...history.ul);
  const maxPing = Math.max(60, ...history.ping);

  const plotLine = (data, maxVal, color, fillAlpha = 0) => {
    const step = w / (MAX_POINTS - 1);
    ctx.beginPath();
    data.forEach((v, idx) => {
      const x = idx * step;
      const y = h - 10 - (clamp(v / maxVal, 0, 1) * (h - 22));
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.2;
    ctx.stroke();

    if (fillAlpha > 0) {
      ctx.lineTo(w, h);
      ctx.lineTo(0, h);
      ctx.closePath();
      ctx.fillStyle = fillAlpha;
      ctx.fill();
    }
  };

  plotLine(history.dl, maxSpeed, "#38bdf8", "rgba(56, 189, 248, 0.12)");
  plotLine(history.ul, maxSpeed, "#a855f7", 0);
  plotLine(history.ping, maxPing, "#f59e0b", 0);
}

function applySnapshot(s) {
  if (!s) return;

  const stateLower = (s.state || "Healthy").toLowerCase();
  els.statePill.className = `state-pill state-${stateLower}`;
  els.stateText.textContent = (s.state || "Healthy").toUpperCase();

  els.dlSpeed.textContent = Number(s.download_mbps || 0).toFixed(2);
  els.ulSpeed.textContent = Number(s.upload_mbps || 0).toFixed(2);
  els.pingVal.textContent = s.ping_ms !== null && s.ping_ms !== undefined ? Math.round(s.ping_ms) : "--";
  els.lossVal.textContent = Number(s.packet_loss_pct || 0).toFixed(0);

  els.bandChip.textContent = `Band: ${s.band || "--"}`;
  els.rsrpVal.textContent = s.rsrp_dbm !== null && s.rsrp_dbm !== undefined ? s.rsrp_dbm.toFixed(1) : "--";
  els.sinrVal.textContent = s.sinr_db !== null && s.sinr_db !== undefined ? s.sinr_db.toFixed(1) : "--";

  // RSRP range -125 to -75 dBm; SINR range -5 to +20 dB
  updateGauge(els.rsrpArc, s.rsrp_dbm, -125, -75);
  updateGauge(els.sinrArc, s.sinr_db, -5, 20);

  els.dnsVal.textContent = s.active_dns || "Auto (DHCP)";
  els.mtuVal.textContent = s.active_mtu ? `${s.active_mtu}` : "Default (1500)";
  els.pausedVal.textContent = s.paused_count ?? 0;
  els.lastActionVal.textContent = s.last_action || "Running";

  els.autoToggle.checked = Boolean(s.auto_optimize);
  els.priorityToggle.checked = Boolean(s.priority_mode);

  if (s.active_profile) {
    els.activeProfileBadge.textContent = `branch: ${s.active_profile}`;
    els.profileButtons.querySelectorAll(".branch-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.profile === s.active_profile);
    });
  }
  if (s.active_profile_desc) {
    els.profileDesc.textContent = s.active_profile_desc;
  }

  if (s.interface_name !== undefined) {
    const adminTxt = s.is_admin ? "Admin Active" : "Standard User (Limited)";
    els.ifaceBadge.textContent = `Interface: ${s.interface_name || "None"} • ${adminTxt}`;
  }
  if (s.is_mock !== undefined) {
    els.mockChip.textContent = s.is_mock ? "SIMULATION" : "LIVE ROUTER";
  }

  if (Array.isArray(s.events) && s.events.length > 0) {
    els.eventList.innerHTML = s.events
      .slice(-12)
      .reverse()
      .map((msg) => `<li>${msg}</li>`)
      .join("");
  }

  history.dl.push(Number(s.download_mbps || 0));
  history.ul.push(Number(s.upload_mbps || 0));
  history.ping.push(Number(s.ping_ms || 0));
  if (history.dl.length > MAX_POINTS) history.dl.shift();
  if (history.ul.length > MAX_POINTS) history.ul.shift();
  if (history.ping.length > MAX_POINTS) history.ping.shift();
  drawChart();
}

window.updateDashboard = applySnapshot;

async function pollState() {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const snap = await window.pywebview.api.get_state();
    applySnapshot(snap);
  } catch (err) {
    console.error("Failed polling backend:", err);
  }
}

els.autoToggle.addEventListener("change", () => {
  window.pywebview?.api?.set_auto_optimize(els.autoToggle.checked);
});

els.priorityToggle.addEventListener("change", () => {
  window.pywebview?.api?.set_priority_mode(els.priorityToggle.checked);
});

els.boostBtn.addEventListener("click", async () => {
  if (!window.pywebview?.api || els.boostBtn.disabled) return;
  els.boostBtn.disabled = true;
  els.boostText.textContent = "Optimizing...";
  try {
    const snap = await window.pywebview.api.boost_now();
    applySnapshot(snap);
  } finally {
    els.boostBtn.disabled = false;
    els.boostText.textContent = "Boost Now";
  }
});

els.profileButtons.addEventListener("click", async (event) => {
  const btn = event.target.closest(".branch-btn");
  if (!btn || !window.pywebview?.api) return;
  const profileName = btn.dataset.profile;
  if (!profileName) return;
  const snap = await window.pywebview.api.checkout_profile(profileName);
  applySnapshot(snap);
});

els.trayBtn.addEventListener("click", () => {
  window.pywebview?.api?.minimize_to_tray();
});

els.exitBtn.addEventListener("click", () => {
  window.pywebview?.api?.quit_app();
});

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function setAiModeBadge(mode) {
  const labels = {
    gemini: "GEMINI AI",
    openai: "OPENAI AI",
    offline: "OFFLINE ENGINE",
  };
  els.aiModeBadge.textContent = labels[mode] || "OFFLINE ENGINE";
}

function appendChatMessage(role, text, actions = []) {
  const div = document.createElement("div");
  div.className = `ai-msg ${role}`;
  let html = escapeHtml(text);
  if (Array.isArray(actions) && actions.length > 0) {
    const pills = actions
      .map((a) => `<span class="ai-action-pill">✓ ${escapeHtml(a)}</span>`)
      .join("");
    html += `<div class="ai-actions-row">${pills}</div>`;
  }
  div.innerHTML = html;
  els.aiMessages.appendChild(div);
  els.aiMessages.scrollTop = els.aiMessages.scrollHeight;
}

let aiBusy = false;

async function sendAiPrompt(promptText) {
  const text = (promptText || "").trim();
  if (!text || !window.pywebview?.api || aiBusy) return;
  aiBusy = true;
  appendChatMessage("user", text);
  const thinkingEl = document.createElement("div");
  thinkingEl.className = "ai-msg bot";
  thinkingEl.textContent = "Thinking...";
  els.aiMessages.appendChild(thinkingEl);
  els.aiMessages.scrollTop = els.aiMessages.scrollHeight;

  els.aiSendBtn.disabled = true;
  els.aiSendBtn.textContent = "...";
  try {
    const res = await window.pywebview.api.ask_ai(text);
    thinkingEl.remove();
    if (res) {
      setAiModeBadge(res.mode);
      appendChatMessage("bot", res.reply || "Done.", res.actions || []);
      if (res.snapshot) applySnapshot(res.snapshot);
    } else {
      appendChatMessage("bot", "No response returned from backend.");
    }
  } catch (err) {
    thinkingEl.remove();
    appendChatMessage("bot", `Could not reach AI Copilot backend (${err?.message || err}).`);
  } finally {
    aiBusy = false;
    els.aiSendBtn.disabled = false;
    els.aiSendBtn.textContent = "Send";
  }
}

els.aiOpenBtn.addEventListener("click", () => {
  els.aiDrawer.classList.add("open");
  els.aiDrawer.setAttribute("aria-hidden", "false");
});

els.aiCloseBtn.addEventListener("click", () => {
  els.aiDrawer.classList.remove("open");
  els.aiDrawer.setAttribute("aria-hidden", "true");
});

els.aiQuickChips.addEventListener("click", (event) => {
  const chip = event.target.closest(".ai-chip");
  if (!chip) return;
  sendAiPrompt(chip.dataset.prompt);
});

els.aiForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const text = els.aiInput.value;
  els.aiInput.value = "";
  sendAiPrompt(text);
});

window.addEventListener("pywebviewready", () => {
  pollState();
  window.pywebview?.api?.get_ai_status().then((st) => {
    if (st?.provider) setAiModeBadge(st.provider);
  });
  setInterval(pollState, 1500);
});
