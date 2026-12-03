/* SDMX MCP Workbench — Interactive Client & Live X-Ray Streamer */

(() => {
  function loadSessionTotals() {
    try {
      const raw = sessionStorage.getItem("sdmx_obs_session_totals");
      if (raw) {
        const parsed = JSON.parse(raw);
        return {
          runs: Number(parsed.runs) || 0,
          totalSteps: Number(parsed.totalSteps) || 0,
          inputTokens: Number(parsed.inputTokens) || 0,
          outputTokens: Number(parsed.outputTokens) || 0,
          costUsd: Number(parsed.costUsd) || 0,
        };
      }
    } catch (_) {}
    return { runs: 0, totalSteps: 0, inputTokens: 0, outputTokens: 0, costUsd: 0 };
  }

  function loadProviderKeys() {
    const keys = {};
    try {
      const raw = sessionStorage.getItem("sdmx_obs_provider_keys");
      if (raw) Object.assign(keys, JSON.parse(raw));
    } catch (_) {}
    const legacyKey = sessionStorage.getItem("sdmx_obs_api_key") || "";
    if (legacyKey && !keys.anthropic) {
      keys.anthropic = legacyKey;
    }
    return keys;
  }

  const state = {
    config: null,
    presetId: "unicef-fmr",
    customBaseUrl: "",
    protocolMode: "pr151",
    toolProfile: sessionStorage.getItem("sdmx_obs_tool_profile") || "lean",
    helpDepth: localStorage.getItem("sdmx_obs_help_depth") || "simple",
    helpTopic: "overview",
    provider: sessionStorage.getItem("sdmx_obs_provider") || "anthropic",
    providerBaseUrl: sessionStorage.getItem("sdmx_obs_provider_base_url") || "",
    customModel: sessionStorage.getItem("sdmx_obs_custom_model") || "",
    providerKeys: loadProviderKeys(),
    model: "",
    maxSteps: Number(sessionStorage.getItem("sdmx_obs_max_steps")) || 8,
    maxStepsCap: 25,
    accessCode: sessionStorage.getItem("sdmx_obs_access_code") || "",
    sessionTotals: loadSessionTotals(),
    history: [],
    isRunning: false,
    abortController: null,
    lastRun: null,
  };

  // DOM refs
  const els = {
    registrySelect: document.getElementById("registry-select"),
    customUrlWrap: document.getElementById("custom-url-wrap"),
    customUrlInput: document.getElementById("custom-url-input"),
    segButtons: document.querySelectorAll(".seg-btn"),
    probeBtn: document.getElementById("probe-btn"),
    emptyProbeBtn: document.getElementById("empty-probe-btn"),
    emptyHelpBtn: document.getElementById("empty-help-btn"),
    walkthroughBtn: document.getElementById("walkthrough-btn"),
    welcomeTourBtn: document.getElementById("welcome-tour-btn"),
    helpBtn: document.getElementById("help-btn"),
    helpBackdrop: document.getElementById("help-backdrop"),
    helpDrawer: document.getElementById("help-drawer"),
    closeHelpBtn: document.getElementById("close-help-btn"),
    drawerWalkthroughBtn: document.getElementById("drawer-walkthrough-btn"),
    helpNav: document.getElementById("help-nav"),
    helpContent: document.getElementById("help-content"),
    depthButtons: document.querySelectorAll(".depth-btn"),
    tourOverlay: document.getElementById("tour-overlay"),
    tourHighlight: document.getElementById("tour-highlight"),
    tourCard: document.getElementById("tour-card"),
    tourStepBadge: document.getElementById("tour-step-badge"),
    tourTitle: document.getElementById("tour-title"),
    tourText: document.getElementById("tour-text"),
    tourPrevBtn: document.getElementById("tour-prev-btn"),
    tourNextBtn: document.getElementById("tour-next-btn"),
    tourSkipBtn: document.getElementById("tour-skip-btn"),
    settingsBtn: document.getElementById("settings-btn"),
    keyStatusDot: document.getElementById("key-status-dot"),
    keyStatusLabel: document.getElementById("key-status-label"),
    exportMdBtn: document.getElementById("export-md-btn"),
    exportJsonBtn: document.getElementById("export-json-btn"),
    bannerName: document.getElementById("banner-name"),
    bannerEngine: document.getElementById("banner-engine"),
    bannerBadge: document.getElementById("banner-badge"),
    bannerUrl: document.getElementById("banner-url"),
    bannerNotes: document.getElementById("banner-notes"),
    starterPrompts: document.getElementById("starter-prompts"),
    chatLog: document.getElementById("chat-log"),
    chatForm: document.getElementById("chat-form"),
    promptInput: document.getElementById("prompt-input"),
    sendBtn: document.getElementById("send-btn"),
    clearChatBtn: document.getElementById("clear-chat-btn"),
    workspace: document.getElementById("workspace"),
    paneResizer: document.getElementById("pane-resizer"),
    modelSelect: document.getElementById("model-select"),
    toolProfileSelect: document.getElementById("tool-profile-select"),
    stepsInlineInput: document.getElementById("steps-inline-input"),
    discoveryUnitsToggle: document.getElementById("discovery-units-toggle"),
    xrayProtocolPill: document.getElementById("xray-protocol-pill"),
    xrayLiveBadge: document.getElementById("xray-live-badge"),
    xrayRunId: document.getElementById("xray-run-id"),
    xrayRail: document.getElementById("xray-rail"),
    mTools: document.getElementById("m-tools"),
    mHttp: document.getElementById("m-http"),
    mTime: document.getElementById("m-time"),
    mTokens: document.getElementById("m-tokens"),
    mCost: document.getElementById("m-cost"),
    sRuns: document.getElementById("s-runs"),
    sAvgSteps: document.getElementById("s-avg-steps"),
    sTokens: document.getElementById("s-tokens"),
    sTokensSplit: document.getElementById("s-tokens-split"),
    sCost: document.getElementById("s-cost"),
    sAvgCost: document.getElementById("s-avg-cost"),
    resetSessionBtn: document.getElementById("reset-session-btn"),
    settingsDialog: document.getElementById("settings-dialog"),
    settingsForm: document.getElementById("settings-form"),
    closeSettingsBtn: document.getElementById("close-settings-btn"),
    cancelSettingsBtn: document.getElementById("cancel-settings-btn"),
    clearKeyBtn: document.getElementById("clear-key-btn"),
    providerSelect: document.getElementById("provider-select"),
    providerNotes: document.getElementById("provider-notes"),
    providerBaseUrlField: document.getElementById("provider-base-url-field"),
    providerBaseUrlInput: document.getElementById("provider-base-url-input"),
    apiKeyLabel: document.getElementById("api-key-label"),
    apiKeyHelp: document.getElementById("api-key-help"),
    apiKeyInput: document.getElementById("api-key-input"),
    customModelField: document.getElementById("custom-model-field"),
    customModelInput: document.getElementById("custom-model-input"),
    serverKeySection: document.getElementById("server-key-section"),
    serverKeyNote: document.getElementById("server-key-note"),
    passcodeField: document.getElementById("passcode-field"),
    accessCodeInput: document.getElementById("access-code-input"),
    maxStepsInput: document.getElementById("max-steps-input"),
    maxStepsVal: document.getElementById("max-steps-val"),
    toast: document.getElementById("toast"),
  };

  function showToast(msg) {
    els.toast.textContent = msg;
    els.toast.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => els.toast.classList.add("hidden"), 2600);
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function renderSimpleMarkdown(text) {
    const safe = escapeHtml(text);
    const lines = safe.split("\n");
    let html = "";
    let listType = null; // "ul" | "ol" | null

    const closeList = () => {
      if (listType) {
        html += `</${listType}>`;
        listType = null;
      }
    };

    const formatInline = (line) =>
      line
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/\*([^*]+)\*/g, "<em>$1</em>")
        .replace(
          /(https?:\/\/[^\s<)]+)/g,
          '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>'
        );

    const splitTableRow = (line) => {
      let inner = line.trim();
      if (inner.startsWith("|")) inner = inner.slice(1);
      if (inner.endsWith("|")) inner = inner.slice(0, -1);
      return inner.split("|").map((cell) => cell.trim());
    };

    const isTableSep = (line) =>
      /^\|?[\s:-]+\|[\s|:-]*$/.test(line.trim()) && line.includes("-");

    for (let i = 0; i < lines.length; i += 1) {
      const line = lines[i].trim();
      if (!line) {
        continue;
      }
      if (/^[-*_]{3,}$/.test(line)) {
        closeList();
        html += "<hr />";
        continue;
      }

      // Markdown table: header row followed by separator row
      if (line.includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1])) {
        closeList();
        const headers = splitTableRow(line);
        i += 2; // skip header + separator
        const rows = [];
        while (i < lines.length && lines[i].trim().includes("|")) {
          rows.push(splitTableRow(lines[i]));
          i += 1;
        }
        i -= 1; // loop increments i
        const thead = headers.map((h) => `<th>${formatInline(h)}</th>`).join("");
        const tbody = rows
          .map(
            (r) =>
              `<tr>${r
                .map((cell) => `<td dir="auto">${formatInline(cell)}</td>`)
                .join("")}</tr>`
          )
          .join("");
        html += `<div class="md-table-wrap"><table class="md-table"><thead><tr>${thead}</tr></thead><tbody>${tbody}</tbody></table></div>`;
        continue;
      }

      const headingMatch = line.match(/^(#{1,4})\s+(.+)$/);
      const olMatch = line.match(/^\d+\.\s+(.+)$/);

      if (headingMatch) {
        closeList();
        const level = Math.min(4, Math.max(2, headingMatch[1].length + 1));
        html += `<h${level}>${formatInline(headingMatch[2])}</h${level}>`;
      } else if (line.startsWith("- ") || line.startsWith("* ")) {
        if (listType !== "ul") {
          closeList();
          html += "<ul>";
          listType = "ul";
        }
        html += `<li dir="auto">${formatInline(line.slice(2))}</li>`;
      } else if (olMatch) {
        if (listType !== "ol") {
          closeList();
          html += "<ol>";
          listType = "ol";
        }
        html += `<li dir="auto">${formatInline(olMatch[1])}</li>`;
      } else {
        closeList();
        html += `<p dir="auto">${formatInline(line)}</p>`;
      }
    }
    closeList();
    return html || "<p>(empty response)</p>";
  }

  function getSelectedPreset() {
    if (!state.config || state.presetId === "custom") return null;
    return state.config.presets.find((p) => p.id === state.presetId) || null;
  }

  function getProviderMeta(providerId = state.provider) {
    const list = state.config?.providers || [];
    return (
      list.find((p) => p.id === providerId) ||
      list[0] || {
        id: "anthropic",
        label: "Anthropic (Claude)",
        short_label: "Claude",
        protocol: "anthropic",
        key_placeholder: "sk-ant-api03-...",
        allow_custom_base_url: false,
        allow_custom_model: false,
        serverKeyAvailable: false,
        models: state.config?.models || [],
      }
    );
  }

  function getActiveApiKey(providerId = state.provider) {
    return (state.providerKeys[providerId] || "").trim();
  }

  function saveProviderKeys() {
    sessionStorage.setItem("sdmx_obs_provider_keys", JSON.stringify(state.providerKeys));
    if (state.providerKeys.anthropic) {
      sessionStorage.setItem("sdmx_obs_api_key", state.providerKeys.anthropic);
    } else {
      sessionStorage.removeItem("sdmx_obs_api_key");
    }
  }

  function populateModelsForProvider(providerId = state.provider) {
    const prov = getProviderMeta(providerId);
    const models = prov.models || [];
    els.modelSelect.innerHTML = "";
    const customId = prov.allow_custom_model ? state.customModel.trim() : "";
    if (customId && !models.some((m) => m.id === customId)) {
      const customOpt = document.createElement("option");
      customOpt.value = customId;
      customOpt.textContent = `${customId} (Custom)`;
      els.modelSelect.appendChild(customOpt);
    }
    for (const m of models) {
      const opt = document.createElement("option");
      opt.value = m.id;
      opt.textContent = m.label;
      els.modelSelect.appendChild(opt);
    }
    if (customId) {
      state.model = customId;
    } else if (!models.some((m) => m.id === state.model)) {
      state.model = models[0]?.id || "";
    }
    els.modelSelect.value = state.model;
  }

  function syncSettingsModalForProvider(providerId) {
    const prov = getProviderMeta(providerId);
    els.providerNotes.textContent = prov.notes || "";
    els.apiKeyLabel.textContent = `${prov.label} API Key (Bring Your Own Key)`;
    els.apiKeyInput.placeholder = prov.key_placeholder || "API key";
    els.apiKeyInput.value = state.providerKeys[providerId] || "";
    els.providerBaseUrlField.classList.toggle("hidden", !prov.allow_custom_base_url);
    els.providerBaseUrlInput.value = state.providerBaseUrl || prov.default_base_url || "";
    els.customModelField.classList.toggle("hidden", !prov.allow_custom_model);
    els.customModelInput.value = prov.allow_custom_model ? state.customModel : "";

    const requiresPasscode = Boolean(state.config?.auth?.serverKeyRequiresPasscode);
    if (prov.serverKeyAvailable) {
      els.serverKeySection.classList.remove("hidden");
      if (requiresPasscode) {
        els.serverKeyNote.textContent = `Protected by shared access passcode (${prov.short_label}).`;
        els.passcodeField.classList.remove("hidden");
      } else {
        els.serverKeyNote.textContent = `Ready to use for ${prov.short_label} — no personal API key required.`;
        els.passcodeField.classList.add("hidden");
      }
    } else {
      els.serverKeySection.classList.add("hidden");
      els.passcodeField.classList.add("hidden");
    }
  }

  function updateKeyStatus() {
    const auth = state.config?.auth || {};
    const prov = getProviderMeta();
    const activeKey = getActiveApiKey();
    const isLocalCustom = prov.allow_custom_base_url && /^http:\/\/(localhost|127\.0\.0\.1)/i.test(state.providerBaseUrl);
    if (activeKey) {
      els.keyStatusDot.className = "status-dot status-dot-ready";
      els.keyStatusLabel.textContent = `${prov.short_label} · BYOK`;
    } else if (isLocalCustom) {
      els.keyStatusDot.className = "status-dot status-dot-ready";
      els.keyStatusLabel.textContent = `${prov.short_label} · Local`;
    } else if (prov.serverKeyAvailable && !auth.serverKeyRequiresPasscode) {
      els.keyStatusDot.className = "status-dot status-dot-ready";
      els.keyStatusLabel.textContent = `${prov.short_label} · Server`;
    } else if (prov.serverKeyAvailable && state.accessCode) {
      els.keyStatusDot.className = "status-dot status-dot-ready";
      els.keyStatusLabel.textContent = `${prov.short_label} · Passcode`;
    } else {
      els.keyStatusDot.className = "status-dot status-dot-empty";
      els.keyStatusLabel.textContent = "Configure Key";
    }
  }

  function updateRegistryBanner() {
    const preset = getSelectedPreset();
    els.starterPrompts.innerHTML = "";
    if (preset) {
      els.customUrlWrap.classList.add("hidden");
      els.bannerName.textContent = preset.name;
      els.bannerEngine.textContent = preset.engine_label;
      els.bannerBadge.textContent = preset.badge;
      els.bannerBadge.classList.remove("hidden");
      els.bannerUrl.textContent = preset.base_url;
      els.bannerNotes.textContent = preset.notes;

      for (const sample of preset.sample_prompts || []) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "starter-chip";
        btn.textContent = sample.label;
        btn.addEventListener("click", () => {
          els.promptInput.value = sample.prompt;
          els.promptInput.focus();
        });
        els.starterPrompts.appendChild(btn);
      }
    } else {
      els.customUrlWrap.classList.remove("hidden");
      els.bannerName.textContent = "Custom SDMX 2.1 Registry";
      els.bannerEngine.textContent = "HTTPS Validated";
      els.bannerBadge.classList.add("hidden");
      els.bannerUrl.textContent = state.customBaseUrl || "Enter an https://.../rest URL above";
      els.bannerNotes.textContent =
        "SSRF-protected: only public HTTPS SDMX 2.1 REST endpoints are permitted.";
    }
  }

  // One pinned sdmx-mcp commit per mode. Ids match backend/modes.py and vendor/pins.json.
  const PROTOCOL_MODES = {
    legacy: { label: "Legacy (upstream main)", pill: "pill-legacy" },
    pr151: { label: "PR #151 (submitted fix)", pill: "pill-pr" },
    arabic: { label: "Arabic preview (EN+AR)", pill: "pill-arabic" },
  };

  function protocolDisplayLabel(mode) {
    return (PROTOCOL_MODES[mode] || PROTOCOL_MODES.pr151).label;
  }

  function updateProtocolBadge() {
    els.segButtons.forEach((btn) => {
      const active = btn.dataset.mode === state.protocolMode;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-checked", String(active));
    });
    const mode = PROTOCOL_MODES[state.protocolMode] || PROTOCOL_MODES.pr151;
    els.xrayProtocolPill.textContent = mode.label;
    els.xrayProtocolPill.className = `pill ${mode.pill}`;
  }

  function estimateClientCost(modelId, inTok, outTok, cacheReadTok = 0, cacheWriteTok = 0, providerId = state.provider) {
    const provModels = getProviderMeta(providerId).models || [];
    const m =
      provModels.find((item) => item.id === modelId) ||
      (state.config?.models || []).find((item) => item.id === modelId);
    if (!m) return 0;
    return (
      (inTok / 1_000_000) * m.input_per_mtok +
      (outTok / 1_000_000) * m.output_per_mtok +
      (cacheReadTok / 1_000_000) * (m.cache_read_per_mtok || 0) +
      (cacheWriteTok / 1_000_000) * (m.cache_write_per_mtok || m.input_per_mtok)
    );
  }

  function renderSessionTotals(override = null) {
    const t = override || state.sessionTotals;
    const runs = t.runs || 0;
    const steps = t.totalSteps || 0;
    const totalTok = (t.inputTokens || 0) + (t.outputTokens || 0);
    const cost = Number(t.costUsd || 0);
    els.sRuns.textContent = String(runs);
    els.sAvgSteps.textContent = runs > 0 ? (steps / runs).toFixed(1) : "—";
    els.sTokens.textContent = totalTok.toLocaleString();
    els.sTokensSplit.textContent = `(${(t.inputTokens || 0).toLocaleString()} in / ${(t.outputTokens || 0).toLocaleString()} out)`;
    els.sCost.textContent = `$${cost.toFixed(4)}`;
    els.sAvgCost.textContent = runs > 0 ? `($${(cost / runs).toFixed(4)}/run)` : "";
  }

  function saveSessionTotals() {
    sessionStorage.setItem("sdmx_obs_session_totals", JSON.stringify(state.sessionTotals));
    renderSessionTotals();
  }

  function setMetrics({ tools = 0, http = 0, durationMs = null, inTok = 0, outTok = 0, cost = null }) {
    els.mTools.textContent = String(tools);
    els.mHttp.textContent = String(http);
    els.mTime.textContent = durationMs != null ? `${(durationMs / 1000).toFixed(2)}s` : "—";
    els.mTokens.textContent =
      inTok || outTok ? `${inTok.toLocaleString()} / ${outTok.toLocaleString()}` : "—";
    els.mCost.textContent = cost != null ? `$${Number(cost).toFixed(4)}` : "—";
  }

  function statusPillClass(code) {
    if (code >= 200 && code < 300) return "pill-verified";
    if (code === 404) return "pill-warn";
    return "pill-rejected";
  }

  function createWirePacketEl(wire) {
    const div = document.createElement("div");
    div.className = "wire-packet";
    const isNone = !wire.accept || wire.accept === "(none)" || wire.accept === "*/*";
    const kb = wire.bytes ? `${(wire.bytes / 1024).toFixed(1)} KB` : "0 B";
    const ms = wire.durationMs != null ? `${wire.durationMs} ms` : "";

    div.innerHTML = `
      <div class="wire-top">
        <div class="wire-url-row">
          <span class="wire-method">${escapeHtml(wire.method || "GET")}</span>
          <span class="wire-url">${escapeHtml(wire.url || "")}</span>
        </div>
        <div class="trace-meta">
          <span class="pill ${statusPillClass(wire.statusCode)}">${escapeHtml(wire.statusCode)} ${escapeHtml(wire.reason || "")}</span>
          <span>${escapeHtml(ms)}</span>
          <span>${escapeHtml(kb)}</span>
        </div>
      </div>
      <div class="wire-headers">
        <span><strong>Accept:</strong> <span class="${isNone ? "wire-accept-none" : "wire-accept-ok"}">${escapeHtml(wire.accept || "(none)")}</span></span>
        ${wire.acceptLanguage ? `<span><strong>Accept-Language:</strong> <span class="wire-accept-ok">${escapeHtml(wire.acceptLanguage)}</span></span>` : ""}
        ${wire.contentType ? `<span><strong>Content-Type:</strong> ${escapeHtml(wire.contentType)}</span>` : ""}
      </div>
      ${
        wire.bodyPreview
          ? `<details class="trace-details">
              <summary>Response body preview</summary>
              <pre>${escapeHtml(wire.bodyPreview)}</pre>
            </details>`
          : ""
      }
    `;
    return div;
  }

  function createToolCardEl({ stepNum, callId, name, argumentsObj }) {
    const card = document.createElement("div");
    card.className = "trace-card";
    card.dataset.callId = callId;
    card.innerHTML = `
      <div class="trace-card-head">
        <div class="trace-title-group">
          <span class="step-badge step-badge-tool">MCP #${stepNum}</span>
          <span class="trace-tool-name">${escapeHtml(name)}</span>
          <span class="tool-status-slot pill pill-live">Running…</span>
        </div>
        <div class="trace-meta tool-meta-slot"></div>
      </div>
      <div class="trace-args">${escapeHtml(JSON.stringify(argumentsObj || {}, null, 2))}</div>
      <div class="wire-list hidden"></div>
      <div class="tool-result-slot"></div>
    `;
    return card;
  }

  function appendUserBubble(text) {
    const welcome = els.chatLog.querySelector(".chat-welcome");
    if (welcome) welcome.remove();
    const wrap = document.createElement("div");
    wrap.className = "msg";
    wrap.innerHTML = `<div class="msg-user">${escapeHtml(text)}</div>`;
    els.chatLog.appendChild(wrap);
    els.chatLog.scrollTop = els.chatLog.scrollHeight;
  }

  function appendAssistantCard({ title, text, isError = false, provenance = [] }) {
    const welcome = els.chatLog.querySelector(".chat-welcome");
    if (welcome) welcome.remove();
    const card = document.createElement("div");
    card.className = `msg-assistant${isError ? " msg-error" : ""}`;

    let provHtml = "";
    for (const item of provenance) {
      if (item.value == null && !item.queryURL) continue;
      provHtml += `
        <div class="provenance-card">
          <div class="prov-kicker">Verified SDMX Provenance · ${escapeHtml(item.tool || "MCP")}</div>
          ${
            item.value != null
              ? `<div class="prov-hero">
                  <span class="prov-value">${escapeHtml(item.value)}</span>
                  ${item.unit ? `<span class="prov-unit">${escapeHtml(item.unit)}</span>` : ""}
                </div>`
              : ""
          }
          <div class="prov-meta">
            ${item.period ? `<span><strong>Period:</strong> <span class="mono">${escapeHtml(item.period)}</span></span>` : ""}
            ${item.flowRef ? `<span><strong>Flow:</strong> <span class="mono">${escapeHtml(item.flowRef)}</span></span>` : ""}
            ${item.status ? `<span><strong>Status:</strong> ${escapeHtml(item.status)}</span>` : ""}
          </div>
          ${
            item.queryURL
              ? `<a class="prov-url" href="${escapeHtml(item.queryURL)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.queryURL)}</a>`
              : ""
          }
        </div>
      `;
    }

    card.innerHTML = `
      <div class="msg-assistant-head">
        <span>${escapeHtml(title)}</span>
        <span class="mono">${escapeHtml(protocolDisplayLabel(state.protocolMode).toUpperCase())}</span>
      </div>
      <div class="msg-body">${renderSimpleMarkdown(text)}</div>
      ${provHtml}
    `;
    els.chatLog.appendChild(card);
    els.chatLog.scrollTop = els.chatLog.scrollHeight;
  }

  function setBusy(busy) {
    state.isRunning = busy;
    els.sendBtn.disabled = busy;
    els.probeBtn.disabled = busy;
    els.sendBtn.textContent = busy ? "Running…" : "Run";
    els.xrayLiveBadge.classList.toggle("hidden", !busy);
  }

  function enableExport(runRecord) {
    state.lastRun = runRecord;
    els.exportMdBtn.disabled = !runRecord;
    els.exportJsonBtn.disabled = !runRecord;
  }

  // Zero-Key Live Registry Wire Probe
  async function runProbe() {
    if (state.isRunning) return;
    setBusy(true);
    els.xrayRail.innerHTML = "";
    els.xrayRunId.textContent = "wire-probe";
    setMetrics({});

    try {
      const res = await fetch("/api/probe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          presetId: state.presetId,
          customBaseUrl: state.presetId === "custom" ? state.customBaseUrl : null,
          protocolMode: state.protocolMode,
          sampleQuery: "GDP",
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }

      const readyCard = document.createElement("div");
      readyCard.className = "trace-card";
      readyCard.innerHTML = `
        <div class="trace-card-head">
          <div class="trace-title-group">
            <span class="step-badge">PROBE</span>
            <span class="trace-tool-name">${escapeHtml(data.baseUrl)}</span>
            <span class="pill ${data.ok ? "pill-verified" : "pill-rejected"}">${data.ok ? "PASS" : "FAILED"}</span>
          </div>
          <div class="trace-meta"><span>${data.toolCount} MCP tools</span></div>
        </div>
      `;
      els.xrayRail.appendChild(readyCard);

      data.steps.forEach((step, idx) => {
        const card = createToolCardEl({
          stepNum: idx + 1,
          callId: step.callId,
          name: step.tool,
          argumentsObj: step.arguments,
        });
        const statusSlot = card.querySelector(".tool-status-slot");
        const metaSlot = card.querySelector(".tool-meta-slot");
        const wireList = card.querySelector(".wire-list");
        const resultSlot = card.querySelector(".tool-result-slot");

        statusSlot.className = `tool-status-slot pill ${step.ok ? "pill-verified" : "pill-rejected"}`;
        statusSlot.textContent = step.ok ? step.summary || "OK" : "Error";
        metaSlot.textContent = step.durationMs != null ? `${step.durationMs} ms` : "";

        if (step.wire && step.wire.length > 0) {
          wireList.classList.remove("hidden");
          for (const w of step.wire) wireList.appendChild(createWirePacketEl(w));
        } else if (step.ok) {
          statusSlot.insertAdjacentHTML("afterend", ' <span class="pill pill-cached">CACHE HIT · 0 HTTP</span>');
        }

        resultSlot.innerHTML = `
          <details class="trace-details"${step.ok ? "" : " open"}>
            <summary>${step.ok ? "MCP response JSON" : "Error detail"}</summary>
            <pre>${escapeHtml(step.resultPreview || "")}</pre>
          </details>
        `;
        els.xrayRail.appendChild(card);
      });

      setMetrics({
        tools: data.steps.length,
        http: data.httpRequests,
        durationMs: data.durationMs,
      });

      appendAssistantCard({
        title: `Zero-Key Wire Probe (${data.ok ? "Passed" : "Failed"})`,
        isError: !data.ok,
        text: data.ok
          ? `Successfully connected to \`${data.baseUrl}\` in **${protocolDisplayLabel(state.protocolMode)}** mode (${data.steps.length} MCP calls, ${data.httpRequests} HTTP requests, ${(data.durationMs / 1000).toFixed(2)}s). Inspect the exact HTTP headers on the right.`
          : `Probe failed on \`${data.baseUrl}\` in **${protocolDisplayLabel(state.protocolMode)}** mode: \`${data.steps[data.steps.length - 1]?.summary || "Request failed"}\`. Inspect the HTTP wire packet on the right.${state.protocolMode === "legacy" ? " Then switch Mode to **PR #151** and click **Test Wire** again." : ""}`,
      });

      enableExport({
        kind: "probe",
        timestamp: new Date().toISOString(),
        ...data,
      });
    } catch (err) {
      appendAssistantCard({
        title: "Wire Probe Error",
        isError: true,
        text: err.message || String(err),
      });
    } finally {
      setBusy(false);
    }
  }

  function setMaxSteps(val) {
    const cap = state.maxStepsCap || 25;
    const clamped = Math.max(1, Math.min(cap, Math.round(Number(val) || 8)));
    state.maxSteps = clamped;
    sessionStorage.setItem("sdmx_obs_max_steps", String(clamped));
    if (els.stepsInlineInput) els.stepsInlineInput.value = String(clamped);
    if (els.maxStepsInput) els.maxStepsInput.value = String(clamped);
    if (els.maxStepsVal) els.maxStepsVal.textContent = String(clamped);
  }

  function appendStepLimitCard({ stepsUsed, maxStepsHardCap, suggestedExtraSteps, resumeMessages, originalPrompt, priorMetrics, runCtx }) {
    const card = document.createElement("div");
    card.className = "step-limit-card";
    const remaining = Math.max(0, maxStepsHardCap - stepsUsed);
    const defaultAdd = Math.min(remaining, suggestedExtraSteps || 6);

    if (remaining <= 0) {
      card.innerHTML = `
        <div class="step-limit-head">
          <span class="step-limit-title">Maximum Step Ceiling Reached (${stepsUsed} / ${maxStepsHardCap} steps)</span>
        </div>
        <p class="step-limit-desc">
          The run hit the server's hard safety cap of ${maxStepsHardCap} steps. Inspect the retrieved SDMX results on the X-Ray rail or narrow your question with a specific flow ID.
        </p>
      `;
      els.chatLog.appendChild(card);
      els.chatLog.scrollTop = els.chatLog.scrollHeight;
      return;
    }

    card.innerHTML = `
      <div class="step-limit-head">
        <span class="step-limit-title">Step Limit Reached (${stepsUsed} steps used)</span>
        <span class="pill pill-legacy">Paused — ready to resume</span>
      </div>
      <p class="step-limit-desc">
        Claude already gathered the tool results shown on the X-Ray rail and needs more steps to finish. Would you like to increase the step budget and continue from here? The run continues on the registry and in the mode it started with (${escapeHtml(protocolDisplayLabel(runCtx?.protocolMode))}).
      </p>
      <div class="step-limit-actions">
        <button type="button" class="btn btn-secondary quick-add" data-add="4">+4 steps</button>
        <button type="button" class="btn btn-secondary quick-add" data-add="8">+8 steps</button>
        <label class="steps-inline">
          <span>Custom +</span>
          <input type="number" class="steps-num mono custom-add-input" min="1" max="${remaining}" value="${defaultAdd}" />
        </label>
        <button type="button" class="btn btn-primary continue-btn">Continue Run</button>
      </div>
    `;

    const triggerResume = (extraSteps) => {
      const add = Math.max(1, Math.min(remaining, Number(extraSteps) || defaultAdd));
      card.querySelectorAll("button, input").forEach((el) => (el.disabled = true));
      card.querySelector(".pill").textContent = `Resumed (+${add} steps)`;
      card.querySelector(".pill").className = "pill pill-verified";
      // Also bump the visible maxSteps selector if the user needed more steps
      setMaxSteps(Math.min(maxStepsHardCap, stepsUsed + add));
      runChat(originalPrompt, {
        resumeMessages,
        stepOffset: stepsUsed,
        extraSteps: add,
        priorMetrics,
        runCtx,
      });
    };

    card.querySelectorAll(".quick-add").forEach((btn) => {
      btn.addEventListener("click", () => triggerResume(btn.dataset.add));
    });
    const customInput = card.querySelector(".custom-add-input");
    card.querySelector(".continue-btn").addEventListener("click", () => {
      triggerResume(customInput.value);
    });

    els.chatLog.appendChild(card);
    els.chatLog.scrollTop = els.chatLog.scrollHeight;
  }

  // Full Multi-Provider LLM + SDMX MCP Streaming Run (supports seamless resume on step limit)
  async function runChat(prompt, resumeOpts = null) {
    if (state.isRunning) return;

    const isResume = Boolean(resumeOpts && resumeOpts.resumeMessages);
    const activeProviderId = (isResume && resumeOpts.runCtx?.provider) || state.provider;
    const prov = getProviderMeta(activeProviderId);
    const activeKey = getActiveApiKey(activeProviderId);
    const auth = state.config?.auth || {};
    const activeProviderBaseUrl =
      (isResume && resumeOpts.runCtx?.providerBaseUrl) ||
      (prov.allow_custom_base_url ? state.providerBaseUrl.trim() : null);
    const isLocalCustom =
      prov.allow_custom_base_url && /^http:\/\/(localhost|127\.0\.0\.1)/i.test(activeProviderBaseUrl || "");
    const hasAuth =
      Boolean(activeKey) ||
      isLocalCustom ||
      (prov.serverKeyAvailable && (!auth.serverKeyRequiresPasscode || Boolean(state.accessCode)));

    if (!hasAuth || (prov.allow_custom_base_url && !activeProviderBaseUrl)) {
      syncSettingsModalForProvider(state.provider);
      els.providerSelect.value = state.provider;
      els.settingsDialog.showModal();
      showToast(
        prov.allow_custom_base_url && !activeProviderBaseUrl
          ? "Enter your OpenAI-compatible Base URL to run"
          : `Add a ${prov.label} API key (or demo passcode) to run`
      );
      return;
    }

    // A run keeps the registry, mode, provider and model it started with. A resumed run must not
    // pick up whatever the switches say now, or its trace would mix two modes under one label.
    const runCtx = (isResume && resumeOpts.runCtx) || {
      presetId: state.presetId,
      customBaseUrl: state.presetId === "custom" ? state.customBaseUrl : null,
      baseUrl: getSelectedPreset()?.base_url || state.customBaseUrl,
      protocolMode: state.protocolMode,
      provider: prov.id,
      providerLabel: prov.short_label,
      providerBaseUrl: activeProviderBaseUrl,
      model: state.model,
      toolProfile: state.toolProfile,
      discoveryUnits: els.discoveryUnitsToggle.checked,
    };
    if (!isResume) {
      appendUserBubble(prompt);
      els.xrayRail.innerHTML = "";
      els.xrayRunId.textContent = "connecting…";
      setMetrics({});
    } else {
      const divider = document.createElement("div");
      divider.className = "trace-card";
      divider.innerHTML = `
        <div class="trace-card-head">
          <div class="trace-title-group">
            <span class="step-badge">RESUME</span>
            <span class="trace-tool-name">Continuing from step ${resumeOpts.stepOffset} (+${resumeOpts.extraSteps} steps)</span>
          </div>
        </div>
      `;
      els.xrayRail.appendChild(divider);
    }

    setBusy(true);

    const prior = resumeOpts?.priorMetrics || {
      tools: 0,
      http: 0,
      inTokens: 0,
      outTokens: 0,
      durationMs: 0,
      cost: 0,
      provenance: [],
      events: [],
    };

    const runRecord = {
      kind: "chat",
      timestamp: new Date().toISOString(),
      prompt,
      presetId: runCtx.presetId,
      baseUrl: runCtx.baseUrl,
      protocolMode: runCtx.protocolMode,
      provider: runCtx.provider,
      model: runCtx.model,
      events: [...prior.events],
      summary: null,
      answer: "",
    };

    const toolCardsById = new Map();
    let toolCounter = prior.tools;
    let httpCounter = prior.http;
    let inTokens = prior.inTokens;
    let outTokens = prior.outTokens;
    let latestProvenance = [...prior.provenance];
    let stepLimitEvent = null;

    // Track delta for THIS stream call so cumulative session totals never double-count
    const sessionBase = { ...state.sessionTotals };
    let streamSteps = 0;
    let streamInTokens = 0;
    let streamOutTokens = 0;
    let streamCacheReadTokens = 0;
    let streamCacheWriteTokens = 0;
    let streamCost = 0;
    let sessionCommitted = false;

    const previewSessionTotals = () => {
      renderSessionTotals({
        runs: sessionBase.runs + (isResume ? 0 : 1),
        totalSteps: (sessionBase.totalSteps || 0) + streamSteps,
        inputTokens: sessionBase.inputTokens + streamInTokens + streamCacheReadTokens + streamCacheWriteTokens,
        outputTokens: sessionBase.outputTokens + streamOutTokens,
        costUsd: sessionBase.costUsd + streamCost,
      });
    };

    const commitSessionTotals = (finalCostUsd = null) => {
      if (sessionCommitted) return;
      const totalStreamIn = streamInTokens + streamCacheReadTokens + streamCacheWriteTokens;
      if (totalStreamIn === 0 && streamOutTokens === 0 && streamSteps === 0 && isResume) return;
      sessionCommitted = true;
      state.sessionTotals = {
        runs: sessionBase.runs + (isResume ? 0 : 1),
        totalSteps: (sessionBase.totalSteps || 0) + streamSteps,
        inputTokens: sessionBase.inputTokens + totalStreamIn,
        outputTokens: sessionBase.outputTokens + streamOutTokens,
        costUsd: sessionBase.costUsd + (finalCostUsd != null ? finalCostUsd : streamCost),
      };
      saveSessionTotals();
    };

    const headers = { "Content-Type": "application/json" };
    if (activeKey) {
      headers["X-LLM-Key"] = activeKey;
      if (runCtx.provider === "anthropic") {
        headers["X-Anthropic-Key"] = activeKey;
      }
    }
    if (state.accessCode) headers["X-Access-Code"] = state.accessCode;

    try {
      const response = await fetch("/api/chat/stream", {
        method: "POST",
        headers,
        body: JSON.stringify({
          prompt,
          history: state.history,
          presetId: runCtx.presetId,
          customBaseUrl: runCtx.customBaseUrl,
          protocolMode: runCtx.protocolMode,
          provider: runCtx.provider,
          providerBaseUrl: runCtx.providerBaseUrl,
          model: runCtx.model,
          maxSteps: isResume ? resumeOpts.extraSteps : state.maxSteps,
          discoveryUnits: runCtx.discoveryUnits,
          toolProfile: runCtx.toolProfile,
          resumeMessages: isResume ? resumeOpts.resumeMessages : null,
          stepOffset: isResume ? resumeOpts.stepOffset : 0,
        }),
      });

      if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        throw new Error(errData.detail || `Server returned HTTP ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        let boundary;
        while ((boundary = buffer.indexOf("\n\n")) !== -1) {
          const rawEvent = buffer.slice(0, boundary).trim();
          buffer = buffer.slice(boundary + 2);
          if (!rawEvent.startsWith("data:")) continue;
          const payload = rawEvent.slice(5).trim();
          if (payload === "[DONE]") continue;

          const ev = JSON.parse(payload);
          if (ev.type !== "step_limit_reached") {
            runRecord.events.push(ev);
          }

          if (ev.type === "run_started") {
            els.xrayRunId.textContent = `run:${ev.runId}`;
            runRecord.baseUrl = ev.baseUrl;
          } else if (ev.type === "mcp_ready" && !isResume) {
            const card = document.createElement("div");
            card.className = "trace-card";
            const toolBadge =
              ev.toolProfile === "lean" && ev.totalToolCount
                ? `${ev.toolCount} / ${ev.totalToolCount} lean tools`
                : `${ev.toolCount} tools`;
            const cachePill = ev.supportsPromptCache
              ? '<span class="pill pill-cached">Prompt Cache ON</span>'
              : "";
            card.innerHTML = `
              <div class="trace-card-head">
                <div class="trace-title-group">
                  <span class="step-badge">INIT</span>
                  <span class="trace-tool-name">Isolated sdmx-mcp Worker Ready</span>
                  <span class="pill pill-verified">${escapeHtml(toolBadge)}</span>
                  ${cachePill}
                </div>
                <div class="trace-meta"><span>${escapeHtml(runRecord.baseUrl)}</span></div>
              </div>
            `;
            els.xrayRail.appendChild(card);
          } else if (ev.type === "llm_turn_end") {
            streamSteps += 1;
            const turnIn = ev.inputTokens || 0;
            const turnOut = ev.outputTokens || 0;
            const turnCacheRead = ev.cacheReadTokens || 0;
            const turnCacheWrite = ev.cacheWriteTokens || 0;
            inTokens += turnIn + turnCacheRead + turnCacheWrite;
            outTokens += turnOut;
            streamInTokens += turnIn;
            streamOutTokens += turnOut;
            streamCacheReadTokens += turnCacheRead;
            streamCacheWriteTokens += turnCacheWrite;
            streamCost = estimateClientCost(
              runCtx.model,
              streamInTokens,
              streamOutTokens,
              streamCacheReadTokens,
              streamCacheWriteTokens,
              runCtx.provider
            );
            setMetrics({
              tools: toolCounter,
              http: httpCounter,
              inTok: inTokens,
              outTok: outTokens,
              cost: prior.cost + streamCost,
            });
            previewSessionTotals();

            const cacheTag =
              turnCacheRead > 0
                ? `<span class="pill pill-cached">${turnCacheRead.toLocaleString()} cached</span>`
                : turnCacheWrite > 0
                ? `<span class="pill pill-subtle">${turnCacheWrite.toLocaleString()} cache primed</span>`
                : "";

            const turnActor = (ev.providerLabel || runCtx.providerLabel || "LLM").toUpperCase();
            const card = document.createElement("div");
            card.className = "trace-card";
            card.innerHTML = `
              <div class="trace-card-head">
                <div class="trace-title-group">
                  <span class="step-badge step-badge-llm">${escapeHtml(turnActor)} TURN ${ev.step}</span>
                  <span class="muted-xs mono">${escapeHtml(ev.stopReason || "")}</span>
                  ${cacheTag}
                </div>
                <div class="trace-meta">
                  <span>${ev.durationMs} ms</span>
                  <span>${(turnIn + turnCacheRead + turnCacheWrite).toLocaleString()} in / ${turnOut.toLocaleString()} out</span>
                </div>
              </div>
              ${ev.thinkingNote ? `<div class="trace-args">${escapeHtml(ev.thinkingNote)}</div>` : ""}
            `;
            els.xrayRail.appendChild(card);
          } else if (ev.type === "tool_call") {
            toolCounter += 1;
            setMetrics({ tools: toolCounter, http: httpCounter, inTok: inTokens, outTok: outTokens });
            const card = createToolCardEl({
              stepNum: toolCounter,
              callId: ev.callId,
              name: ev.name,
              argumentsObj: ev.arguments,
            });
            toolCardsById.set(ev.callId, card);
            els.xrayRail.appendChild(card);
          } else if (ev.type === "http_wire") {
            httpCounter += 1;
            setMetrics({ tools: toolCounter, http: httpCounter, inTok: inTokens, outTok: outTokens });
            const card = toolCardsById.get(ev.callId);
            if (card) {
              const wireList = card.querySelector(".wire-list");
              wireList.classList.remove("hidden");
              wireList.appendChild(createWirePacketEl(ev));
            }
          } else if (ev.type === "tool_result") {
            if (ev.provenance) latestProvenance.push(ev.provenance);
            const card = toolCardsById.get(ev.callId);
            if (card) {
              const statusSlot = card.querySelector(".tool-status-slot");
              const metaSlot = card.querySelector(".tool-meta-slot");
              const resultSlot = card.querySelector(".tool-result-slot");

              statusSlot.className = `tool-status-slot pill ${ev.ok ? "pill-verified" : "pill-rejected"}`;
              statusSlot.textContent = ev.ok ? "OK" : "Error";
              if (ev.cacheHit) {
                statusSlot.insertAdjacentHTML("afterend", ' <span class="pill pill-cached">CACHE HIT · 0 HTTP</span>');
              }
              metaSlot.textContent = `${ev.durationMs ?? 0} ms · ${(ev.resultLength || 0).toLocaleString()} chars`;
              resultSlot.innerHTML = `
                <details class="trace-details">
                  <summary>MCP response payload (${(ev.resultLength || 0).toLocaleString()} chars)</summary>
                  <pre>${escapeHtml(ev.resultPreview || "")}</pre>
                </details>
              `;
            }
          } else if (ev.type === "assistant_text") {
            runRecord.answer = ev.text || "";
          } else if (ev.type === "step_limit_reached") {
            stepLimitEvent = ev;
          } else if (ev.type === "run_complete") {
            const streamFinalCost = ev.estimatedCostUsd != null ? Number(ev.estimatedCostUsd) : streamCost;
            commitSessionTotals(streamFinalCost);
            const totalDuration = prior.durationMs + (ev.durationMs || 0);
            const totalCost = prior.cost + streamFinalCost;
            const mergedSummary = {
              ...ev,
              toolCalls: toolCounter,
              httpRequests: httpCounter,
              durationMs: totalDuration,
              inputTokens: inTokens,
              outputTokens: outTokens,
              estimatedCostUsd: totalCost,
              provenance: latestProvenance,
            };
            runRecord.summary = mergedSummary;
            setMetrics({
              tools: toolCounter,
              http: httpCounter,
              durationMs: totalDuration,
              inTok: inTokens,
              outTok: outTokens,
              cost: totalCost,
            });
            if (stepLimitEvent) {
              appendStepLimitCard({
                stepsUsed: stepLimitEvent.stepsUsed,
                maxStepsHardCap: stepLimitEvent.maxStepsHardCap,
                suggestedExtraSteps: stepLimitEvent.suggestedExtraSteps,
                resumeMessages: stepLimitEvent.resumeMessages,
                originalPrompt: prompt,
                runCtx,
                priorMetrics: {
                  tools: toolCounter,
                  http: httpCounter,
                  inTokens,
                  outTokens,
                  durationMs: totalDuration,
                  cost: totalCost,
                  provenance: latestProvenance,
                  events: runRecord.events,
                },
              });
            } else if (runRecord.answer) {
              appendAssistantCard({
                title: `${runCtx.providerLabel || "LLM"} (${runCtx.model})`,
                text: runRecord.answer,
                provenance: latestProvenance,
              });
              state.history.push({ role: "user", content: prompt });
              state.history.push({ role: "assistant", content: runRecord.answer });
            }
            enableExport(runRecord);
          } else if (ev.type === "error") {
            appendAssistantCard({
              title: "Run Error",
              isError: true,
              text: ev.message || "Unexpected error",
            });
          }

          els.xrayRail.scrollTop = els.xrayRail.scrollHeight;
        }
      }
    } catch (err) {
      appendAssistantCard({
        title: "Request Failed",
        isError: true,
        text: err.message || String(err),
      });
    } finally {
      if (streamInTokens > 0 || streamOutTokens > 0) {
        commitSessionTotals();
      }
      setBusy(false);
    }
  }

  function buildMarkdownExport(run) {
    const lines = [
      `# SDMX MCP Workbench — Run Report`,
      ``,
      `- **Timestamp:** ${run.timestamp}`,
      `- **Registry:** \`${run.baseUrl}\``,
      `- **Protocol Mode:** \`${run.protocolMode}\``,
    ];
    if (run.kind === "chat") {
      lines.push(`- **Provider:** \`${run.provider || "anthropic"}\``);
      lines.push(`- **Model:** \`${run.model}\``);
      if (run.summary) {
        lines.push(
          `- **Metrics:** ${run.summary.toolCalls} MCP calls · ${run.summary.httpRequests} HTTP requests · ${(run.summary.durationMs / 1000).toFixed(2)}s · ${run.summary.inputTokens} in / ${run.summary.outputTokens} out tokens · ~$${Number(run.summary.estimatedCostUsd).toFixed(4)}`
        );
      }
      lines.push(``, `## Prompt`, ``, run.prompt, ``, `## Answer`, ``, run.answer || "(none)", ``, `## HTTP Wire Trace`, ``);
      for (const ev of run.events) {
        if (ev.type === "http_wire") {
          lines.push(
            `- \`${ev.method} ${ev.url}\` → **${ev.statusCode}** (${ev.durationMs} ms, \`Accept: ${ev.accept}\`)`
          );
        }
      }
    } else {
      lines.push(`- **Status:** ${run.ok ? "PASS" : "FAILED"} (${run.httpRequests} HTTP requests, ${run.durationMs} ms)`, ``, `## Probe Steps`, ``);
      for (const step of run.steps || []) {
        lines.push(`### \`${step.tool}\` — ${step.ok ? "OK" : "FAILED"} (${step.durationMs} ms)`);
        for (const w of step.wire || []) {
          lines.push(`- \`${w.method} ${w.url}\` → **${w.statusCode}** (\`Accept: ${w.accept}\`)`);
        }
        lines.push(``);
      }
    }
    return lines.join("\n");
  }

  // Initialization & Event Wiring
  async function init() {
    const res = await fetch("/api/config");
    state.config = await res.json();

    // Populate registries
    els.registrySelect.innerHTML = "";
    for (const preset of state.config.presets) {
      const opt = document.createElement("option");
      opt.value = preset.id;
      opt.textContent = `${preset.name} — ${preset.engine === "fusion" ? "Fusion Registry" : ".Stat Suite"}`;
      if (preset.available === false) {
        opt.disabled = true;
        opt.textContent += " (coming soon)";
        if (preset.unavailable_note) opt.title = preset.unavailable_note;
      }
      els.registrySelect.appendChild(opt);
    }
    const customOpt = document.createElement("option");
    customOpt.value = "custom";
    customOpt.textContent = "Custom SDMX 2.1 URL…";
    els.registrySelect.appendChild(customOpt);
    els.registrySelect.value = state.presetId;

    // Populate providers & models
    const providers = state.config.providers || [];
    els.providerSelect.innerHTML = "";
    for (const p of providers) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.label;
      els.providerSelect.appendChild(opt);
    }
    if (!providers.some((p) => p.id === state.provider)) {
      state.provider = providers[0]?.id || "anthropic";
    }
    els.providerSelect.value = state.provider;
    populateModelsForProvider(state.provider);
    syncSettingsModalForProvider(state.provider);

    state.maxStepsCap = state.config.limits?.maxSteps || 25;
    if (els.stepsInlineInput) els.stepsInlineInput.max = String(state.maxStepsCap);
    if (els.maxStepsInput) els.maxStepsInput.max = String(state.maxStepsCap);
    setMaxSteps(state.maxSteps);
    if (els.toolProfileSelect) els.toolProfileSelect.value = state.toolProfile;

    // Restore saved split pane width
    const savedSplit = Number(localStorage.getItem("sdmx_obs_split_pct"));
    if (savedSplit >= 24 && savedSplit <= 74) {
      els.workspace.style.setProperty("--chat-col", `${savedSplit}%`);
    }

    updateRegistryBanner();
    updateProtocolBadge();
    updateKeyStatus();
    renderSessionTotals();
  }

  // Draggable Split-Pane Resizer
  if (els.paneResizer && els.workspace) {
    const applySplitPct = (pct) => {
      const clamped = Math.max(24, Math.min(74, pct));
      els.workspace.style.setProperty("--chat-col", `${clamped.toFixed(1)}%`);
      localStorage.setItem("sdmx_obs_split_pct", clamped.toFixed(1));
    };

    els.paneResizer.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      els.paneResizer.setPointerCapture(e.pointerId);
      els.workspace.classList.add("is-resizing");

      const onMove = (moveEvent) => {
        const rect = els.workspace.getBoundingClientRect();
        if (rect.width <= 0) return;
        const pct = ((moveEvent.clientX - rect.left) / rect.width) * 100;
        applySplitPct(pct);
      };

      const onUp = () => {
        els.workspace.classList.remove("is-resizing");
        els.paneResizer.removeEventListener("pointermove", onMove);
        els.paneResizer.removeEventListener("pointerup", onUp);
        els.paneResizer.removeEventListener("pointercancel", onUp);
      };

      els.paneResizer.addEventListener("pointermove", onMove);
      els.paneResizer.addEventListener("pointerup", onUp);
      els.paneResizer.addEventListener("pointercancel", onUp);
    });

    els.paneResizer.addEventListener("dblclick", () => {
      applySplitPct(44);
      showToast("Split reset to default (44% / 56%)");
    });

    els.paneResizer.addEventListener("keydown", (e) => {
      const current = parseFloat(getComputedStyle(els.workspace).getPropertyValue("--chat-col")) || 44;
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        applySplitPct(current - 3);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        applySplitPct(current + 3);
      }
    });
  }

  els.registrySelect.addEventListener("change", () => {
    state.presetId = els.registrySelect.value;
    updateRegistryBanner();
  });

  els.customUrlInput.addEventListener("input", () => {
    state.customBaseUrl = els.customUrlInput.value.trim();
    if (state.presetId === "custom") {
      els.bannerUrl.textContent = state.customBaseUrl || "Enter an https://.../rest URL above";
    }
  });

  els.segButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      state.protocolMode = btn.dataset.mode;
      updateProtocolBadge();
    });
  });

  els.modelSelect.addEventListener("change", () => {
    state.model = els.modelSelect.value;
  });

  els.toolProfileSelect.addEventListener("change", () => {
    state.toolProfile = els.toolProfileSelect.value;
    sessionStorage.setItem("sdmx_obs_tool_profile", state.toolProfile);
  });

  els.stepsInlineInput.addEventListener("change", () => {
    setMaxSteps(els.stepsInlineInput.value);
  });

  els.probeBtn.addEventListener("click", runProbe);
  els.emptyProbeBtn.addEventListener("click", runProbe);

  els.chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const prompt = els.promptInput.value.trim();
    if (!prompt) return;
    els.promptInput.value = "";
    runChat(prompt);
  });

  els.promptInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      els.chatForm.requestSubmit();
    }
  });

  els.clearChatBtn.addEventListener("click", () => {
    state.history = [];
    els.chatLog.innerHTML = "";
    showToast("Conversation cleared (session totals preserved)");
  });

  els.resetSessionBtn.addEventListener("click", () => {
    state.sessionTotals = { runs: 0, totalSteps: 0, inputTokens: 0, outputTokens: 0, costUsd: 0 };
    saveSessionTotals();
    showToast("Session step, token & cost totals reset");
  });

  // Settings Modal
  els.settingsBtn.addEventListener("click", () => {
    els.providerSelect.value = state.provider;
    syncSettingsModalForProvider(state.provider);
    els.accessCodeInput.value = state.accessCode;
    els.maxStepsInput.value = String(state.maxSteps);
    els.maxStepsVal.textContent = String(state.maxSteps);
    els.settingsDialog.showModal();
  });

  els.providerSelect.addEventListener("change", () => {
    syncSettingsModalForProvider(els.providerSelect.value);
  });

  els.maxStepsInput.addEventListener("input", () => {
    els.maxStepsVal.textContent = els.maxStepsInput.value;
  });

  els.closeSettingsBtn.addEventListener("click", () => els.settingsDialog.close());
  els.cancelSettingsBtn.addEventListener("click", () => els.settingsDialog.close());

  els.clearKeyBtn.addEventListener("click", () => {
    const selectedProvider = els.providerSelect.value || state.provider;
    delete state.providerKeys[selectedProvider];
    saveProviderKeys();
    state.accessCode = "";
    state.providerBaseUrl = "";
    state.customModel = "";
    sessionStorage.removeItem("sdmx_obs_access_code");
    sessionStorage.removeItem("sdmx_obs_provider_base_url");
    sessionStorage.removeItem("sdmx_obs_custom_model");
    els.apiKeyInput.value = "";
    els.accessCodeInput.value = "";
    els.providerBaseUrlInput.value = "";
    els.customModelInput.value = "";
    populateModelsForProvider(state.provider);
    updateKeyStatus();
    showToast("Cleared saved key & overrides from this browser session");
  });

  els.settingsForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const chosenProvider = els.providerSelect.value || "anthropic";
    const prov = getProviderMeta(chosenProvider);
    state.provider = chosenProvider;
    sessionStorage.setItem("sdmx_obs_provider", state.provider);

    const enteredKey = els.apiKeyInput.value.trim();
    if (enteredKey) state.providerKeys[chosenProvider] = enteredKey;
    else delete state.providerKeys[chosenProvider];
    saveProviderKeys();

    if (prov.allow_custom_base_url) {
      state.providerBaseUrl = els.providerBaseUrlInput.value.trim();
      if (state.providerBaseUrl) sessionStorage.setItem("sdmx_obs_provider_base_url", state.providerBaseUrl);
      else sessionStorage.removeItem("sdmx_obs_provider_base_url");
    }
    if (prov.allow_custom_model) {
      state.customModel = els.customModelInput.value.trim();
      if (state.customModel) sessionStorage.setItem("sdmx_obs_custom_model", state.customModel);
      else sessionStorage.removeItem("sdmx_obs_custom_model");
    } else {
      state.customModel = "";
      sessionStorage.removeItem("sdmx_obs_custom_model");
    }

    state.accessCode = els.accessCodeInput.value.trim();
    setMaxSteps(els.maxStepsInput.value);
    if (state.accessCode) sessionStorage.setItem("sdmx_obs_access_code", state.accessCode);
    else sessionStorage.removeItem("sdmx_obs_access_code");

    populateModelsForProvider(state.provider);
    updateKeyStatus();
    els.settingsDialog.close();
    showToast(`Saved ${prov.short_label} settings for this browser session`);
  });

  // Exports
  els.exportMdBtn.addEventListener("click", async () => {
    if (!state.lastRun) return;
    const md = buildMarkdownExport(state.lastRun);
    await navigator.clipboard.writeText(md);
    showToast("Copied Markdown run report to clipboard");
  });

  els.exportJsonBtn.addEventListener("click", () => {
    if (!state.lastRun) return;
    const blob = new Blob([JSON.stringify(state.lastRun, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `sdmx-mcp-trace-${Date.now()}.json`;
    a.click();
    URL.revokeObjectURL(url);
    showToast("Downloaded JSON trace");
  });

  // =========================================================================
  // Help & Explainer Sidebar (Simple <-> Technical) + Floating Tooltips
  // =========================================================================
  const HELP_TOPICS = [
    {
      id: "overview",
      nav: "How It Works",
      kicker: "Architecture Overview",
      title: "How AI Agents Talk to Official Statistics via MCP",
      simple: `
        <p>Normally, an AI assistant answers statistical questions from memory — which means numbers can be outdated or invented. The <strong>MCP (Model Context Protocol)</strong> is an open standard that lets <strong>any compatible AI model</strong> (Claude, ChatGPT/OpenAI, Gemini, or open-weight models) query live official statistical registries directly.</p>
        <ul>
          <li><strong>Step 1 — You ask a question</strong> in plain English, or (e.g., UAE GDP or inflation).</li>
          <li><strong>Step 2 — The AI agent picks official tools</strong> instead of guessing: find the dataset, check its dimensions, and request the exact cell.</li>
          <li><strong>Step 3 — The MCP server translates</strong> those calls into real SDMX 2.1 web requests to the statistical office.</li>
          <li><strong>Step 4 — Verified answer</strong> returns with the exact number, unit, period, and clickable source URL.</li>
        </ul>
        <div class="help-callout"><strong>Note on models:</strong> MCP itself is completely model-agnostic. This alpha Workbench ships with Anthropic Claude wired in as its first built-in agent, while the exact same <code>sdmx-mcp</code> server works with any MCP client or LLM provider.</div>
      `,
      technical: `
        <p><strong>MCP is provider-agnostic:</strong> any LLM client supporting the Model Context Protocol (Anthropic Claude, OpenAI, Gemini, Cursor, or custom agent harnesses) can connect to <code>sdmx-mcp</code> over <code>stdio</code> or Streamable HTTP. This alpha Workbench currently integrates Anthropic's Messages API as its built-in agent runner.</p>
        <p>Each chat turn spawns an isolated Python subprocess (<code>backend/mcp_worker.py</code>) hosting the pinned, unmodified <code>sdmx-mcp</code> FastMCP server for the chosen mode bound to the chosen <code>SDMX_BASE_URL</code>. Per-run isolation ensures concurrent users hitting different registries never share mutable module globals or caches.</p>
        <ul>
          <li><strong>Transport:</strong> FastAPI streams Server-Sent Events (SSE) for agent turns, MCP tool calls, nested <code>httpx</code> wire hooks, and structured provenance.</li>
          <li><strong>Safety:</strong> Public HTTPS-only SSRF validation (blocking loopback, RFC1918, and cloud metadata IPs) plus strict SDMX identifier validation on <code>flowRef</code> and <code>agency</code>.</li>
          <li><strong>Grounding:</strong> Runs at <code>temperature=0.0</code> with system rules forbidding ungrounded numeric recall.</li>
        </ul>
      `,
    },
    {
      id: "registry",
      nav: "Target Registries",
      kicker: "SDMX 2.1 Data Sources",
      title: "Choosing a Statistical Registry (.Stat Suite vs. Fusion Registry)",
      simple: `
        <p>Official statistical offices publish data through <strong>SDMX 2.1</strong> web APIs. The registries in this app run on one of two engines:</p>
        <ul>
          <li><strong>.Stat Suite (SIS-CC, open source):</strong> Used by OECD, ABS Australia, SIS-CC Demo/QA, and FCSC UAEStat (coming soon here).</li>
          <li><strong>Fusion Registry:</strong> Used by UNICEF and GCC-Stat (covering all 6 Gulf countries in Arabic &amp; English).</li>
        </ul>
        <p>Pick any preset from the <strong>Registry</strong> dropdown, or choose <strong>Custom SDMX 2.1 URL…</strong> to test another public agency's <code>https://.../rest</code> endpoint.</p>
        <div class="help-callout"><strong>Arabic:</strong> use <strong>GCC-Stat</strong> or <strong>SIS-CC QA</strong> for bilingual English + Arabic registries. FCSC UAEStat is coming soon.</div>
      `,
      technical: `
        <p>Although both engines implement SDMX 2.1 REST, their strictness differs significantly:</p>
        <ul>
          <li><strong>Fusion Registry:</strong> Accepts legacy query shortcuts (<code>?format=sdmx-json</code>, <code>?labels=both</code>), requires 3-part <code>version=1.0.0</code> in structure <code>Accept</code> headers, and returns multi-locale <code>names</code> dicts when sent <code>Accept-Language: *</code>.</li>
          <li><strong>.Stat Suite (NSI WS):</strong> Rejects <code>?labels=</code> with <code>HTTP 403</code> or <code>422</code> depending on version, rejects unnegotiated structure requests with <code>HTTP 406</code> or XML, requires 2-part <code>version=1.0</code>, and returns <code>HTTP 500</code> on <code>Accept-Language: *</code> (requiring explicit <code>Accept-Language: en,ar</code>).</li>
        </ul>
        <p>Custom URLs are validated via DNS resolution in <code>backend/security.py</code> to prevent SSRF.</p>
      `,
    },
    {
      id: "mode",
      nav: "The Modes",
      kicker: "Before, Submitted, and Preview",
      title: "What Changes Between Legacy, PR #151, and Arabic Preview?",
      simple: `
        <p>Each Mode button runs a different, unmodified version of the server:</p>
        <ul>
          <li><strong>Legacy:</strong> The upstream UNICEF server, <code>unicef-drp/sdmx-mcp</code> main at commit <code>1fcda80</code>: its server code, unmodified.</li>
          <li><strong>PR #151 (default):</strong> The fix submitted to UNICEF as pull request #151 (commit <code>6d19f18</code>): its server code, unmodified. It makes <code>.Stat Suite</code> registries work and leaves UNICEF's own results unchanged.</li>
          <li><strong>Arabic preview:</strong> A separate preview branch on top of PR #151 (commit <code>87249de</code>): adds Unicode + Arabic-normalized tokenization, bilingual EN/AR label merging, and automatic <code>Accept-Language</code> adaptation (<code>en,ar</code> for <code>.Stat Suite</code>, omitted for Fusion Registry).</li>
        </ul>
        <div class="help-callout"><strong>Try it live:</strong> Select <strong>ABS Australia</strong>, switch to <em>Legacy</em> and click <strong>Test Wire</strong>. Switch to <em>PR #151</em> and click <strong>Test Wire</strong> again. Then switch to <strong>GCC-Stat</strong> + <em>Arabic preview</em> and search for <code>الناتج المحلي</code>.</div>
      `,
      technical: `
        <p><strong>How each version is pinned:</strong> <code>vendor/pins.json</code> names a repository, a full commit hash and the SHA-256 of each file for every mode. The build downloads those files from GitHub at that commit and stops if any hash differs; every run's worker checks again that the folder holds exactly those files with nothing extra before loading the server, and starts with no inherited server settings. No server function is replaced. The Workbench adds wire tracing (hooks on the server's own HTTP client) and its own argument check before a tool call. Turning <strong>Unit probes</strong> off changes one server setting for that run. Libraries such as <code>fastmcp</code> and <code>httpx</code> are shared by both modes, not pinned per mode. <code>/healthz</code> lists each mode's repository and commit and the library versions.</p>
        <p><strong>PR #151</strong> changes upstream <code>unicef-drp/sdmx-mcp</code> in these ways:</p>
        <ul>
          <li><strong>Structure JSON negotiation:</strong> Sends <code>Accept: application/vnd.sdmx.structure+json;version=1.0.0, application/vnd.sdmx.structure+json;version=1.0;q=0.9</code> and drops <code>?format=sdmx-json</code> + trailing <code>/?</code>.</li>
          <li><strong>CSV data requests:</strong> Sent as <code>?format=csv&amp;labels=…</code> first, as upstream does. Only when a registry refuses those parameters is the request repeated with <code>Accept: application/vnd.sdmx.data+csv;labels=…</code>, and that choice is remembered for the registry while the server runs. In this app every run starts a fresh server, so on <code>.Stat Suite</code> each run shows the refused request followed by the accepted one on the wire.</li>
          <li><strong>404 Hierarchy negative cache:</strong> Caches <code>404</code> on <code>/hierarchicalcodelist/{agency}/all/latest</code> for 24h while never caching transient <code>429</code>/<code>5xx</code> errors.</li>
        </ul>
      `,
    },
    {
      id: "wire-probe",
      nav: "Zero-Key Wire Probe",
      kicker: "Instant Testing",
      title: "Test Wire — Live SDMX Check Without an API Key",
      simple: `
        <p>Clicking <strong>Test Wire</strong> talks directly to the selected statistical registry using the MCP server — <strong>without calling Claude and without costing a cent</strong>.</p>
        <p>It runs two quick checks (listing publishing agencies and searching datasets) so you can immediately verify whether a registry is reachable and compare <em>Legacy</em> with <em>PR #151</em>.</p>
      `,
      technical: `
        <p><code>POST /api/probe</code> boots an isolated worker subprocess and invokes <code>list_agencies</code> followed by <code>search_dataflows(query="GDP", limit=5)</code> directly via FastMCP.</p>
        <p>Because the worker caches the dataflow catalog in memory, step 2 demonstrates a <code>0 HTTP</code> cache hit right on the X-Ray rail when step 1 succeeds.</p>
      `,
    },
    {
      id: "auth",
      nav: "API Keys & Privacy",
      kicker: "Security Model",
      title: "How Your AI Provider API Key Is Handled",
      simple: `
        <p>MCP works with any AI model; this alpha Workbench currently uses <strong>Anthropic Claude</strong> as its built-in chat agent. To run live AI questions here, click <strong>Configure Key</strong> and paste an Anthropic API key (<code>sk-ant-...</code>).</p>
        <ul>
          <li>Your key is stored <strong>only in your browser tab's temporary memory</strong> (<code>sessionStorage</code>) and vanishes when you close the tab.</li>
          <li>It is <strong>never written to server disk</strong>, never placed in logs, and never included in exported Markdown/JSON traces.</li>
          <li>If the host administrator configured a shared demo key behind a passcode, you can enter that passcode instead of a personal key.</li>
        </ul>
        <div class="help-callout">Want to connect a different model (OpenAI, Gemini, local LLM)? Point any MCP-compatible client directly at the underlying <code>sdmx-mcp</code> server!</div>
      `,
      technical: `
        <p>BYOK keys travel per request in the <code>X-Anthropic-Key</code> HTTPS header and are passed exclusively to <code>anthropic.AsyncAnthropic(api_key=...)</code> inside <code>backend/agent_runner.py</code>.</p>
        <p>The isolated <code>mcp_worker.py</code> subprocess explicitly strips <code>ANTHROPIC_API_KEY</code> and <code>WORKBENCH_ACCESS_CODE</code> from its environment. Server passcodes are verified with constant-time <code>hmac.compare_digest</code>, and endpoints are protected by a per-IP sliding-window rate limiter.</p>
      `,
    },
    {
      id: "tools",
      nav: "Tools & Token Savings",
      kicker: "Cost Optimization",
      title: "Lean 10 Tools vs. All 31 Tools",
      simple: `
        <p>Every time Claude takes a step, it reads the menu of available MCP tools. The full server has <strong>31 tools</strong> — sending all 31 on every step costs much more in input tokens.</p>
        <ul>
          <li><strong>Lean 10 tools (Recommended):</strong> Keeps the 10 essential tools needed for almost every statistical question — cutting tool menu size by <strong>~64%</strong> and helping Claude choose faster.</li>
          <li><strong>All 31 tools:</strong> Exposes every specialized hierarchy, theme, and planning tool when you want to inspect the complete upstream surface.</li>
        </ul>
      `,
      technical: `
        <p>Measured directly on <code>sdmx-mcp</code> (PR #151): trimming 31 schemas (<code>20,594</code> chars) to 10 core tools with concise 280-char descriptions (<code>7,458</code> chars) reduces per-turn tool schema overhead by <strong>63.8%</strong>.</p>
        <p>Lean mode also minifies JSON tool results (<code>separators=(",", ":")</code>) and caps each tool payload at <code>14,000</code> chars before appending to Claude's message history.</p>
      `,
    },
    {
      id: "steps",
      nav: "Max Steps & Resume",
      kicker: "Agent Control",
      title: "Configuring Max Steps & Seamless Resume",
      simple: `
        <p>Answering a statistical question takes a few back-and-forth steps (search datasets → inspect dimensions → look up codes → fetch the figure). <strong>Max steps</strong> caps how many turns Claude can take before pausing so costs stay predictable.</p>
        <p>If Claude hits your limit mid-way, the app <strong>does not throw away its progress</strong> — a yellow prompt card lets you click <strong>+4 steps</strong>, <strong>+8 steps</strong>, or a custom number to continue right where it paused.</p>
      `,
      technical: `
        <p>When <code>local_step == capped_steps</code> with pending tool results, the backend emits a <code>step_limit_reached</code> SSE event containing serialized <code>resumeMessages</code>. Clicking <strong>Continue Run</strong> posts those messages back with <code>stepOffset</code>, resuming the Anthropic loop without re-executing earlier MCP calls.</p>
        <p>Server hard cap is <code>25</code> steps per run.</p>
      `,
    },
    {
      id: "units",
      nav: "Unit Probes",
      kicker: "Indicator Discovery",
      title: "What Does 'Unit Probes' Do?",
      simple: `
        <p>In SDMX, the unit of measure (like <em>"Deaths per 1,000 live births"</em> vs. <em>"Number of deaths"</em>) often lives inside the data itself rather than the catalog title.</p>
        <p>Turning <strong>Unit probes</strong> on asks the MCP server to sample a tiny data slice during indicator search so Claude sees units early. It is <strong>on</strong> by default because that is the server's own default. Turn it off for faster, lighter queries on rate-limited registries; that run then uses a changed server setting.</p>
      `,
      technical: `
        <p>When off, the worker is started with <code>SDMX_DISCOVERY_UNITS=false</code>; when on, the variable is not set and the server uses its default (on). When enabled, <code>_annotate_units</code> fires a <code>lastNObservations=1</code> probe asking for <code>labels=both</code> (through the URL first, through <code>Accept: application/vnd.sdmx.data+csv;labels=both</code> if the registry refuses) and parses both combined <code>CODE: Label</code> and paired columns via <code>_parse_unit_rows</code>.</p>
      `,
    },
    {
      id: "xray",
      nav: "Protocol & Agent X-Ray",
      kicker: "Live Observability",
      title: "Reading the Live Protocol & Agent X-Ray Rail",
      simple: `
        <p><strong>X-Ray</strong> is simply our name for the live glass-box timeline on the right side of the screen — letting you see everything happening behind Claude's answer:</p>
        <ul>
          <li><strong>CLAUDE TURN cards:</strong> Show how fast Claude thought, how many tokens it used, and how many were served cheaply from cache.</li>
          <li><strong>MCP cards:</strong> Show the exact tool name and arguments Claude chose.</li>
          <li><strong>Nested HTTP wire boxes:</strong> Show the exact URL sent to the statistical office, the <code>Accept</code> &amp; <code>Accept-Language</code> headers, the HTTP status (<code>200 OK</code>, <code>406</code>, <code>404</code>), and response size.</li>
          <li><strong>CACHE HIT · 0 HTTP:</strong> Means the MCP server answered instantly from memory without touching the registry again.</li>
        </ul>
      `,
      technical: `
        <p><code>mcp_worker.py</code> attaches async <code>request</code>/<code>response</code> event hooks to its <code>httpx.AsyncClient</code> and streams structured <code>http_wire</code> JSON-lines immediately as responses arrive. The parent FastAPI process multiplexes these wire packets into the SSE stream correlated by <code>callId</code>.</p>
        <p>Use <strong>Copy MD</strong> or <strong>JSON</strong> in the top bar to export a complete, shareable audit record of any run.</p>
      `,
    },
    {
      id: "cost",
      nav: "Prompt Cache & Cost",
      kicker: "Token Economics",
      title: "Session Totals, Avg Steps & Prompt Caching",
      simple: `
        <p>The top strip shows metrics for the <strong>current run</strong>, while the <strong>Session Total</strong> bar underneath tracks your cumulative runs, <strong>average steps per run</strong>, total tokens, and estimated USD spend even when you switch registries.</p>
        <p><strong>Prompt Caching</strong> is turned on automatically: repeated instructions and tool definitions are billed at <strong>90% off (0.1×)</strong> on steps 2, 3, 4+ and on follow-up questions within 5 minutes.</p>
      `,
      technical: `
        <p>Ephemeral <code>cache_control: {"type": "ephemeral"}</code> breakpoints are placed on the system prompt, the final tool schema, and the latest multi-turn user message.</p>
        <p>Cost estimates apply Anthropic's exact multipliers: base input (<code>1.0×</code>), cache creation (<code>1.25×</code>), cache read (<code>0.10×</code>), and output tokens. Session totals persist in <code>sessionStorage</code> until you click <strong>Reset totals</strong> or close the tab.</p>
      `,
    },
    {
      id: "credits",
      nav: "Credits & Citations",
      kicker: "Open-Source Attribution & Methodology",
      title: "Author, Multi-LLM Council & Original Source Citation",
      simple: `
        <p><strong>SDMX MCP Workbench</strong> · Version <code>v0.4.0-alpha</code> <em>(Experimental Alpha — not an official institutional product)</em></p>
        <p>
          <strong>Author:</strong> <strong>Sasi Atiyah</strong> — Advisor, Senior IT Executive &amp; Data Analytics Professional (Federal Competitiveness and Statistics Centre, UAE)<br/>
          <a href="https://www.linkedin.com/in/sasi-atiyah/" target="_blank" rel="noopener noreferrer">LinkedIn</a> ·
          <a href="https://github.com/sasifuadatiyah" target="_blank" rel="noopener noreferrer">GitHub (@sasifuadatiyah)</a>
        </p>
        <div class="help-callout">
          <strong>How this was built (Multi-LLM Agentic Council):</strong><br/>
          Directed by Sasi Atiyah (Advisor) using a <strong>multi-LLM agentic council</strong> orchestrated in <strong>T3 Code</strong>, where different AI models took distinct specialized roles — research, architecture, coding, security review, UI craft, and cross-checking — rather than relying on a single model. Every change was verified with automated tests, clean Docker builds, and live SDMX 2.1 registry probes.
        </div>
        <div class="help-callout">
          <strong>Upstream Open-Source Attribution:</strong><br/>
          The underlying SDMX MCP server is built on <a href="https://github.com/unicef-drp/sdmx-mcp" target="_blank" rel="noopener noreferrer">unicef-drp/sdmx-mcp</a> (MIT License), created by <strong>Yves Jaques</strong> (Chief, Geospatial and Computational Analytics Unit, UNICEF Innocenti) with Claude — documented in <a href="https://github.com/unicef-drp/sdmx-mcp/blob/main/paper/master.md" target="_blank" rel="noopener noreferrer">A Year of SDMX MCP (Ankara Paper)</a>.
        </div>
      `,
      technical: `
        <p><strong>Build:</strong> <code>sdmx-mcp-workbench v0.4.0-alpha</code> <em>(Experimental Alpha — independent R&amp;D prototype, not an official institutional endorsement)</em></p>
        <p>
          <strong>Author:</strong> <strong>Sasi Atiyah</strong> — Advisor, Senior IT Executive &amp; Data Analytics Professional (25 years across IT, Data Analytics, Data Modeling, Data Warehousing &amp; Integration; FCSC, UAE) ·
          <a href="https://www.linkedin.com/in/sasi-atiyah/" target="_blank" rel="noopener noreferrer">LinkedIn</a> ·
          <a href="https://github.com/sasifuadatiyah" target="_blank" rel="noopener noreferrer">GitHub</a>
        </p>
        <ul>
          <li><strong>Multi-LLM Agentic Council (T3 Code):</strong> Human advisory governance (architecture priorities, SDMX / <code>.Stat Suite</code> interoperability, bilingual Arabic scope, disclosure boundaries, and live UX QA) paired with a cross-provider model council — <strong>Google Gemini</strong> (orchestration, deep code audit, live SDMX probing &amp; full-stack implementation), <strong>Anthropic Claude</strong> (independent review, design &amp; assessment), and <strong>OpenAI Codex / xAI Grok</strong> (cross-model verification &amp; engineering checks) — avoiding single-model blind spots.</li>
          <li><strong>Empirical Verification Gate:</strong> Backed by <code>424</code> upstream <code>pytest</code> checks on the PR #151 branch (<code>429</code> on the Arabic preview branch), <code>37</code> Workbench tests (security, SSRF, multi-provider auth &amp; tool loop, modes, presets, version), non-root Docker builds, and live cross-registry SDMX 2.1 wire probes across UNICEF Fusion Registry, GCC-Stat Fusion Registry, ABS Australia, SIS-CC Demo/QA, and FCSC UAEStat.</li>
          <li><strong>Upstream MCP server:</strong> <a href="https://github.com/unicef-drp/sdmx-mcp" target="_blank" rel="noopener noreferrer">github.com/unicef-drp/sdmx-mcp</a> (base commit <code>1fcda80</code>, MIT License — Yves Jaques, UNICEF Innocenti, with Claude) and reference report <a href="https://github.com/unicef-drp/sdmx-mcp/blob/main/paper/master.md" target="_blank" rel="noopener noreferrer">paper/master.md</a>.</li>
        </ul>
      `,
    },
  ];

  function renderHelpDrawer() {
    els.depthButtons.forEach((btn) => {
      const active = btn.dataset.depth === state.helpDepth;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-checked", String(active));
    });

    els.helpNav.innerHTML = "";
    for (const topic of HELP_TOPICS) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `help-nav-btn${topic.id === state.helpTopic ? " active" : ""}`;
      btn.textContent = topic.nav;
      btn.addEventListener("click", () => {
        state.helpTopic = topic.id;
        renderHelpDrawer();
      });
      els.helpNav.appendChild(btn);
    }

    const activeTopic = HELP_TOPICS.find((t) => t.id === state.helpTopic) || HELP_TOPICS[0];
    const bodyHtml = state.helpDepth === "technical" ? activeTopic.technical : activeTopic.simple;
    const modeLabel = state.helpDepth === "technical" ? "Technical View" : "Simple View";

    els.helpContent.innerHTML = `
      <div class="help-topic-kicker">${escapeHtml(activeTopic.kicker)} · ${modeLabel}</div>
      <h3>${escapeHtml(activeTopic.title)}</h3>
      ${bodyHtml}
    `;
    els.helpContent.scrollTop = 0;
  }

  function openHelp(topicId = null) {
    if (topicId && HELP_TOPICS.some((t) => t.id === topicId)) {
      state.helpTopic = topicId;
    }
    renderHelpDrawer();
    els.helpBackdrop.classList.remove("hidden");
    els.helpDrawer.classList.add("open");
    els.helpDrawer.setAttribute("aria-hidden", "false");
  }

  function closeHelp() {
    els.helpDrawer.classList.remove("open");
    els.helpDrawer.setAttribute("aria-hidden", "true");
    els.helpBackdrop.classList.add("hidden");
  }

  // Floating tooltip for all `.info-btn[data-tip]` buttons
  const tooltipEl = document.createElement("div");
  tooltipEl.className = "floating-tooltip";
  document.body.appendChild(tooltipEl);

  function showInfoTooltip(btn) {
    const tip = btn.getAttribute("data-tip");
    if (!tip) return;
    tooltipEl.textContent = tip;
    tooltipEl.classList.add("visible");
    const rect = btn.getBoundingClientRect();
    const tipRect = tooltipEl.getBoundingClientRect();
    let left = rect.left + rect.width / 2 - tipRect.width / 2;
    left = Math.max(10, Math.min(window.innerWidth - tipRect.width - 10, left));
    let top = rect.bottom + 8;
    if (top + tipRect.height > window.innerHeight - 10) {
      top = Math.max(10, rect.top - tipRect.height - 8);
    }
    tooltipEl.style.left = `${left}px`;
    tooltipEl.style.top = `${top}px`;
  }

  function hideInfoTooltip() {
    tooltipEl.classList.remove("visible");
  }

  document.querySelectorAll(".info-btn, .footer-credits-btn").forEach((btn) => {
    if (btn.hasAttribute("data-tip")) {
      btn.addEventListener("mouseenter", () => showInfoTooltip(btn));
      btn.addEventListener("mouseleave", hideInfoTooltip);
      btn.addEventListener("focus", () => showInfoTooltip(btn));
      btn.addEventListener("blur", hideInfoTooltip);
    }
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      hideInfoTooltip();
      openHelp(btn.getAttribute("data-topic") || "overview");
    });
  });

  els.depthButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      state.helpDepth = btn.dataset.depth;
      localStorage.setItem("sdmx_obs_help_depth", state.helpDepth);
      renderHelpDrawer();
    });
  });

  els.helpBtn?.addEventListener("click", () => openHelp(state.helpTopic));
  els.emptyHelpBtn?.addEventListener("click", () => openHelp("overview"));
  els.closeHelpBtn?.addEventListener("click", closeHelp);
  els.helpBackdrop?.addEventListener("click", closeHelp);

  // =========================================================================
  // Interactive 5-Step Guided Walkthrough
  // =========================================================================
  const TOUR_STEPS = [
    {
      selector: "#tour-target-registry",
      title: "1. Pick an Official SDMX Registry",
      text: "Switch between GCC-Stat (227 bilingual EN+AR flows), SIS-CC QA (.Stat Suite Arabic), UNICEF Fusion Registry, ABS Australia, or enter any public HTTPS SDMX 2.1 URL. FCSC UAEStat is listed as coming soon.",
    },
    {
      selector: "#tour-target-mode",
      title: "2. Pick a Mode: Legacy, PR #151, or Arabic preview",
      text: "Legacy runs upstream UNICEF main. PR #151 runs the submitted .Stat Suite fix. Arabic preview adds bilingual EN+AR search and labels on top of PR #151. Each is one pinned commit, checked byte for byte.",
    },
    {
      selector: "#tour-target-probe",
      title: "3. Test Live Without an API Key",
      text: "Click Test Wire to send real SDMX MCP calls with zero AI cost. Great for verifying connectivity or comparing Legacy with PR #151 on a .Stat Suite registry.",
    },
    {
      selector: "#chat-form",
      title: "4. Ask Your Question (Multi-Provider, Low-Cost Mode)",
      text: "Choose Anthropic, OpenAI, Gemini, Grok, OpenRouter, AI Gateway, or a custom OpenAI-compatible endpoint under Configure Key, pick a starter prompt, and adjust Lean 10 tools or Max steps right here.",
    },
    {
      selector: "#tour-target-xray",
      title: "5. Inspect the Live Protocol & Agent X-Ray",
      text: "Watch every Claude turn, MCP tool call, HTTP header, cache hit, and cumulative session cost stream live — then export the full trace as Markdown or JSON. Drag the center handle to resize!",
    },
  ];

  let tourIndex = -1;

  function positionTourStep() {
    if (tourIndex < 0 || tourIndex >= TOUR_STEPS.length) return;
    const step = TOUR_STEPS[tourIndex];
    const target = document.querySelector(step.selector);
    if (!target) return;

    const rect = target.getBoundingClientRect();
    const pad = 6;
    els.tourHighlight.style.top = `${Math.max(4, rect.top - pad)}px`;
    els.tourHighlight.style.left = `${Math.max(4, rect.left - pad)}px`;
    els.tourHighlight.style.width = `${Math.min(window.innerWidth - 8, rect.width + pad * 2)}px`;
    els.tourHighlight.style.height = `${Math.min(window.innerHeight - 8, rect.height + pad * 2)}px`;

    els.tourStepBadge.textContent = `STEP ${tourIndex + 1} OF ${TOUR_STEPS.length}`;
    els.tourTitle.textContent = step.title;
    els.tourText.textContent = step.text;
    els.tourPrevBtn.disabled = tourIndex === 0;
    els.tourNextBtn.textContent = tourIndex === TOUR_STEPS.length - 1 ? "Finish" : "Next →";

    // Position popover card cleanly without going off-screen
    const cardW = Math.min(360, window.innerWidth - 24);
    const cardH = els.tourCard.offsetHeight || 190;
    let cardLeft = rect.left;
    let cardTop = rect.bottom + 14;

    if (cardTop + cardH > window.innerHeight - 14) {
      cardTop = rect.top - cardH - 14;
    }
    if (cardTop < 14) {
      // Large vertical pane (like X-Ray): place neatly near top-left of pane
      cardTop = Math.max(72, rect.top + 24);
      cardLeft = Math.max(16, rect.left - cardW - 18);
    }
    cardLeft = Math.max(12, Math.min(window.innerWidth - cardW - 12, cardLeft));

    els.tourCard.style.top = `${cardTop}px`;
    els.tourCard.style.left = `${cardLeft}px`;
  }

  function startWalkthrough() {
    closeHelp();
    tourIndex = 0;
    els.tourOverlay.classList.remove("hidden");
    els.tourOverlay.setAttribute("aria-hidden", "false");
    positionTourStep();
  }

  function endWalkthrough() {
    tourIndex = -1;
    els.tourOverlay.classList.add("hidden");
    els.tourOverlay.setAttribute("aria-hidden", "true");
  }

  els.walkthroughBtn?.addEventListener("click", startWalkthrough);
  els.welcomeTourBtn?.addEventListener("click", startWalkthrough);
  els.drawerWalkthroughBtn?.addEventListener("click", startWalkthrough);
  els.tourSkipBtn?.addEventListener("click", endWalkthrough);
  els.tourPrevBtn?.addEventListener("click", () => {
    if (tourIndex > 0) {
      tourIndex -= 1;
      positionTourStep();
    }
  });
  els.tourNextBtn?.addEventListener("click", () => {
    if (tourIndex < TOUR_STEPS.length - 1) {
      tourIndex += 1;
      positionTourStep();
    } else {
      endWalkthrough();
    }
  });

  window.addEventListener("resize", () => {
    if (tourIndex >= 0) positionTourStep();
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (tourIndex >= 0) endWalkthrough();
      else if (els.helpDrawer.classList.contains("open")) closeHelp();
    } else if (tourIndex >= 0 && e.key === "ArrowRight") {
      if (tourIndex < TOUR_STEPS.length - 1) {
        tourIndex += 1;
        positionTourStep();
      } else {
        endWalkthrough();
      }
    } else if (tourIndex >= 0 && e.key === "ArrowLeft" && tourIndex > 0) {
      tourIndex -= 1;
      positionTourStep();
    }
  });

  init().catch((err) => {
    showToast(`Failed to load workbench config: ${err.message}`);
  });
})();
