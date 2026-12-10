/* ==========================================================================
   CV Studio — Interactive Editor, State Manager, Drag & Drop, Live Preview
   ========================================================================== */
(function () {
  "use strict";

  const state = {
    master: null,
    photoInfo: null,
    photoDataUri: null,
    qrSvg: "",
    backups: [],
    previewMode: "visual", // visual | ats | both
    previewZoom: "fit",
    undoStack: [],
    saveTimer: null,
    previewTimer: null,
    photoTimer: null,
    qrTimer: null,
    dragCtx: null,
    collapsedSections: new Set(),
    lastReport: null,
    aiStatus: null,
    aiBusy: false,
    translateCtx: null,
    translating: false,
    pendingBackupLabel: null,
    suggestionsDone: false,
    editRevision: 0,
    saveInFlight: false,
    resaveNeeded: false,
    lastUndoGroup: null,
    lastUndoAt: 0,
    pendingFocusTarget: null,
  };

  const THEME_KEY = "cvstudio.uiTheme";
  const THEME_MODES = ["dark", "light", "auto"];
  const UI_PALETTE_KEY = "cvstudio.uiPalette";
  const GEMINI_MODEL_KEY = "cv_gemini_search_model";
  const JOBS_PIN_KEY = "cv_jobs_pin";
  const JOBS_ADDR_KEY = "cv_jobs_address";
  const JOBS_COORDS_KEY = "cv_jobs_coords";
  const JOBS_TRANSPORT_KEY = "cv_jobs_transport";
  const JOBS_RADIUS_KEY = "cv_jobs_radius";
  const JOBS_SORT_KEY = "cv_jobs_sort";
  const PRESET_BANNER_DISMISSED_KEY = "cv_studio_preset_banner_dismissed_v1";
  const DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite";
  const UI_PALETTES = [
    { id: "obsidian_cyan", name: "Azul Cobalto & Ámbar", colors: ["#0E1522", "#1964D8", "#F0B63A"] },
    { id: "espresso_bronze", name: "Nogal & Oro Champaña", colors: ["#17120E", "#6E4523", "#EBC14D"] },
    { id: "plum_rose", name: "Frambuesa & Azul Pizarra", colors: ["#1B1117", "#B51E66", "#6CA6D6"] },
    { id: "pine_slate", name: "Pasto al Sol & Cobre", colors: ["#11170B", "#4D7C0F", "#E5955E"] },
    { id: "titanium_ice", name: "Titanio & Cian Hielo", colors: ["#111418", "#384452", "#52B8D8"] },
    { id: "crimson_noir", name: "Ónix & Rojo Ladrillo", colors: ["#110F0F", "#AB2A18", "#9EB0C4"] },
  ];
  const UI_PALETTE_IDS = new Set(UI_PALETTES.map((p) => p.id));

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function clone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function escHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(msg, isError) {
    const el = document.createElement("div");
    el.className = `toast ${isError ? "error" : ""}`;
    el.innerHTML = msg;
    $("#toast-container").appendChild(el);
    setTimeout(() => el.remove(), 5500);
  }

  async function postJson(url, payload) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    });
    let data = null;
    try {
      data = await res.json();
    } catch (err) {
      data = null;
    }
    if (!res.ok) {
      const msg = (data && (data.error || data.message)) || `Error HTTP ${res.status}`;
      const error = new Error(msg);
      error.payload = data;
      throw error;
    }
    return data || {};
  }

  /* ========================================================================
     DEFAULTS, TEMA CLARO/OSCURO Y AJUSTES DE IA LOCAL
     ======================================================================== */
  function ensureMasterDefaults() {
    const m = state.master;
    if (!m || typeof m !== "object") return m;
    if (!m.personal) m.personal = {};
    if (!Array.isArray(m.sections)) m.sections = [];
    if (!Array.isArray(m.skills)) m.skills = [];
    if (!Array.isArray(m.presets) || !m.presets.length) {
      m.presets = [{ id: "preset-integral", name: "Enfoque Base", description: "", overrides: {} }];
    } else {
      m.presets.forEach((p) => {
        if (p && p.id === "preset-integral") {
          const cur = String(p.name || "").trim();
          if (!cur || cur === "Perfil Importado (Base)" || cur === "Perfil Integral (Base)") {
            p.name = "Enfoque Base";
          }
        }
      });
    }
    if (!m.activePresetId) m.activePresetId = m.presets[0].id;
    if (!m.activeLanguage) m.activeLanguage = "es";
    if (!m.photo) m.photo = { enabled: true, filename: "foto.jpg", shape: "square", zoom: 1, offsetX: 0, offsetY: 0 };
    if (!m.qr) m.qr = { enabled: false, url: "", label: "LinkedIn / Portafolio" };

    const CVR = window.CVRenderer;
    m.layout = m.layout || {};
    m.layout.palette = CVR ? CVR.safePalette(m.layout.palette) : m.layout.palette || "steel_cyan";
    m.layout.fontFamily = CVR ? CVR.safeFont(m.layout.fontFamily) : m.layout.fontFamily || "calibri";
    m.layout.atsFontFamily = CVR
      ? CVR.safeFont(m.layout.atsFontFamily || m.layout.fontFamily)
      : m.layout.atsFontFamily || m.layout.fontFamily || "calibri";
    m.layout.template = CVR ? CVR.safeTemplate(m.layout.template) : m.layout.template || "auto";
    m.layout.atsTemplate = CVR ? CVR.safeAtsTemplate(m.layout.atsTemplate) : m.layout.atsTemplate || "ats_classic";
    m.layout.paperSize = m.layout.paperSize === "a4" ? "a4" : "letter";

    if (!m.translations || typeof m.translations !== "object") m.translations = {};
    if (!m.translations.en || typeof m.translations.en !== "object") m.translations.en = {};
    ["en", "pt"].forEach((tLang) => {
      if (!m.translations[tLang] || typeof m.translations[tLang] !== "object") m.translations[tLang] = {};
      const node = m.translations[tLang];
      if (!node.personal) node.personal = {};
      if (!node.sections) node.sections = {};
      if (!node.skills) node.skills = {};
      if (!node.presets) node.presets = {};
      if (typeof node.qrLabel !== "string") node.qrLabel = "";
    });

    if (!m.ui || typeof m.ui !== "object") m.ui = {};
    if (!THEME_MODES.includes(m.ui.theme)) {
      const saved = localStorage.getItem(THEME_KEY);
      m.ui.theme = THEME_MODES.includes(saved) ? saved : "dark";
    }
    if (!UI_PALETTE_IDS.has(m.ui.palette)) {
      const savedPal = localStorage.getItem(UI_PALETTE_KEY);
      m.ui.palette = UI_PALETTE_IDS.has(savedPal) ? savedPal : "obsidian_cyan";
    }

    if (!m.ai || typeof m.ai !== "object") m.ai = {};
    if (!["auto", "sensenova", "mistral", "openrouter", "groq", "custom"].includes(m.ai.providerId)) {
      m.ai.providerId = "sensenova";
      m.ai.model = "sensenova-6.8-flash";
    }
    if (typeof m.ai.model !== "string") m.ai.model = "";
    if (m.ai.providerId === "auto") {
      m.ai.model = "auto-rotate";
    } else if (m.ai.providerId === "sensenova" && (!m.ai.model || m.ai.model === "sensenova-6.8-flash-lite")) {
      m.ai.model = "sensenova-6.8-flash";
    }
    delete m.ai.apiKey;
    if (!m.ai.endpoints || typeof m.ai.endpoints !== "object") m.ai.endpoints = {};
    if (!Number.isFinite(Number(m.ai.timeoutSec))) m.ai.timeoutSec = 120;
    if (!Number.isFinite(Number(m.ai.temperature))) m.ai.temperature = 0.2;
    return m;
  }

  function uiPalettePref() {
    if (state.master && state.master.ui && UI_PALETTE_IDS.has(state.master.ui.palette)) {
      return state.master.ui.palette;
    }
    const saved = localStorage.getItem(UI_PALETTE_KEY);
    return UI_PALETTE_IDS.has(saved) ? saved : "obsidian_cyan";
  }

  function applyUiPalette(palId, opts) {
    const p = UI_PALETTE_IDS.has(palId) ? palId : "obsidian_cyan";
    document.documentElement.dataset.uiPalette = p;
    try {
      localStorage.setItem(UI_PALETTE_KEY, p);
    } catch (err) {
      /* almacenamiento no disponible */
    }
    if (state.master) {
      if (!state.master.ui) state.master.ui = {};
      state.master.ui.palette = p;
    }
    renderUiPaletteControls(p);
    if (!(opts && opts.silentSave) && state.master) scheduleSave(false);
  }

  function renderUiPaletteControls(activeId) {
    const active = activeId || uiPalettePref();
    const grid = $("#ui-palette-options");
    if (grid) {
      grid.innerHTML = UI_PALETTES.map(
        (pal) => `
        <button type="button" class="ui-pal-card ${pal.id === active ? "active" : ""}" data-ui-pal="${pal.id}">
          <span class="ui-pal-swatches">${pal.colors.map((c) => `<span style="background:${c}"></span>`).join("")}</span>
          <span class="ui-pal-name">${escHtml(pal.name)}</span>
        </button>`
      ).join("");
      grid.querySelectorAll("[data-ui-pal]").forEach((btn) => {
        btn.onclick = () => {
          applyUiPalette(btn.dataset.uiPal);
        };
      });
    }
    const mini = $("#more-ui-palettes");
    if (mini) {
      mini.innerHTML = UI_PALETTES.map(
        (pal) =>
          `<button type="button" class="mini-pal-dot ${pal.id === active ? "active" : ""}" data-ui-pal="${pal.id}" style="background:${pal.colors[1]}" title="${escHtml(pal.name)}"></button>`
      ).join("");
      mini.querySelectorAll("[data-ui-pal]").forEach((btn) => {
        btn.onclick = () => applyUiPalette(btn.dataset.uiPal);
      });
    }
  }

  function themePref() {
    if (state.master && state.master.ui && THEME_MODES.includes(state.master.ui.theme)) {
      return state.master.ui.theme;
    }
    const saved = localStorage.getItem(THEME_KEY);
    return THEME_MODES.includes(saved) ? saved : "dark";
  }

  function resolvedTheme(pref) {
    if (pref === "light") return "light";
    if (pref === "auto") {
      return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
    }
    return "dark";
  }

  function applyTheme(pref, opts) {
    const p = THEME_MODES.includes(pref) ? pref : "dark";
    const resolved = resolvedTheme(p);
    document.documentElement.dataset.theme = resolved;
    document.documentElement.dataset.themePref = p;
    try {
      localStorage.setItem(THEME_KEY, p);
    } catch (err) {
      /* almacenamiento no disponible: el tema sigue aplicado en memoria */
    }
    if (state.master) {
      if (!state.master.ui) state.master.ui = {};
      state.master.ui.theme = p;
    }
    renderThemeControls(p);
    if (!(opts && opts.silentSave) && state.master) scheduleSave(false);
  }

  function renderThemeControls(pref) {
    const p = pref || themePref();
    $$("[data-theme-choice]").forEach((btn) => btn.classList.toggle("active", btn.dataset.themeChoice === p));
    const badge = $("#theme-state-badge");
    if (badge) badge.textContent = p === "light" ? "Día" : p === "auto" ? "Sistema" : "Noche";
    const btnTheme = $("#btn-theme");
    if (btnTheme) {
      const isLight = resolvedTheme(p) === "light";
      btnTheme.textContent = isLight ? "☾" : "☀";
      btnTheme.title = isLight
        ? "Cambiar a modo noche (Ctrl+Shift+T)"
        : "Cambiar a modo día (Ctrl+Shift+T)";
    }
  }

  function cycleTheme() {
    const current = themePref();
    const next = current === "dark" ? "light" : current === "light" ? "auto" : "dark";
    applyTheme(next);
  }

  function aiSettings() {
    ensureMasterDefaults();
    return state.master.ai;
  }

  function currentAiSelection() {
    const ai = aiSettings();
    return {
      providerId: ai.providerId || "sensenova",
      model: ai.model || "",
      endpoints: ai.endpoints || {},
      timeoutSec: Number(ai.timeoutSec) || 120,
      temperature: Number(ai.temperature) || 0.2,
    };
  }

  function getActiveLang() {
    return (state.master && state.master.activeLanguage) || "es";
  }

  function getActivePreset() {
    if (!state.master) return null;
    const presets = state.master.presets || [];
    return presets.find((p) => p.id === state.master.activePresetId) || presets[0] || null;
  }

  const SHARED_CONTACT_FIELDS = new Set(["fullName", "phone", "email", "location", "linkedin", "website"]);

  function isBasePreset(preset) {
    const p = preset || getActivePreset();
    return Boolean(!p || p.id === "preset-integral");
  }

  function getBaseSharedSections() {
    const secs = state.master && Array.isArray(state.master.sections) ? state.master.sections : [];
    return secs.filter((s) => s && s.sharedAcrossPresets === true);
  }

  function isSharedBaseSectionId(secId) {
    return getBaseSharedSections().some((s) => s.id === secId);
  }

  function isIndependentPreset(preset) {
    const p = preset || getActivePreset();
    if (!p || !p.overrides) return false;
    return Boolean(
      p.overrides.independent ||
      Array.isArray(p.overrides.sections) ||
      Array.isArray(p.overrides.skills)
    );
  }

  function ensureIndependentPresetStorage(preset) {
    const p = preset || getActivePreset();
    if (!p) return null;
    if (!p.overrides || typeof p.overrides !== "object") p.overrides = {};
    p.overrides.independent = true;
    if (!p.overrides.personal || typeof p.overrides.personal !== "object") {
      p.overrides.personal = clone((state.master && state.master.personal) || {});
    }
    if (!Array.isArray(p.overrides.sections)) {
      p.overrides.sections = clone((state.master && state.master.sections) || []);
    }
    if (!Array.isArray(p.overrides.skills)) {
      p.overrides.skills = clone((state.master && state.master.skills) || []);
    }
    if (!p.overrides.layout || typeof p.overrides.layout !== "object") {
      p.overrides.layout = {};
    }
    return p.overrides;
  }

  function getEditableSections() {
    const preset = getActivePreset();
    if (isIndependentPreset(preset)) {
      return ensureIndependentPresetStorage(preset).sections;
    }
    return (state.master && Array.isArray(state.master.sections) ? state.master.sections : []);
  }

  function getEditableSectionsView() {
    const preset = getActivePreset();
    const localSecs = getEditableSections();
    if (!isIndependentPreset(preset)) return localSecs;
    const excluded = new Set((preset.overrides && preset.overrides.excludedSharedSections) || []);
    const shared = getBaseSharedSections().filter((s) => !excluded.has(s.id));
    if (!shared.length) return localSecs;
    const merged = localSecs.slice();
    shared.forEach((bsec) => {
      const idx = merged.findIndex((s) => s && s.id === bsec.id);
      if (idx >= 0) merged[idx] = bsec;
      else merged.push(bsec);
    });
    return merged;
  }

  function getEditableSkills() {
    const preset = getActivePreset();
    if (isIndependentPreset(preset)) {
      return ensureIndependentPresetStorage(preset).skills;
    }
    return (state.master && Array.isArray(state.master.skills) ? state.master.skills : []);
  }

  function getEditableLayout() {
    const base = (state.master && state.master.layout) || {};
    const preset = getActivePreset();
    if (isIndependentPreset(preset)) {
      const ovLayout = (preset.overrides && preset.overrides.layout) || {};
      return { ...base, ...ovLayout };
    }
    return base;
  }

  function setEditableLayoutField(key, val) {
    const preset = getActivePreset();
    if (isIndependentPreset(preset)) {
      const ov = ensureIndependentPresetStorage(preset);
      ov.layout[key] = val;
    } else if (state.master) {
      if (!state.master.layout) state.master.layout = {};
      state.master.layout[key] = val;
    }
  }

  function ensureLangNode(lang) {
    const m = state.master;
    const key = lang === "pt" ? "pt" : "en";
    if (!m.translations) m.translations = {};
    if (!m.translations[key]) {
      m.translations[key] = { personal: {}, qrLabel: "", sections: {}, skills: {}, presets: {} };
    }
    return m.translations[key];
  }

  function ensureEnNode() {
    return ensureLangNode(getActiveLang() === "pt" ? "pt" : "en");
  }

  /* ========================================================================
     RESOLVE MASTER -> RENDERABLE CV (MIRRORS services/storage.py)
     ======================================================================== */
  function resolveClientCv() {
    const m = clone(state.master);
    const lang = (m.activeLanguage || "es").toLowerCase();
    const presets = m.presets || [];
    const preset = presets.find((p) => p.id === m.activePresetId) || presets[0] || null;
    const presetId = preset ? preset.id : "preset-integral";
    const tr = !isIndependentPreset(preset) && lang !== "es" && m.translations && m.translations[lang] ? m.translations[lang] : null;
    const ov = (preset && preset.overrides) || {};
    const independent = isIndependentPreset(preset);

    const personal = m.personal || {};
    if (ov.personal && typeof ov.personal === "object") {
      for (const [k, v] of Object.entries(ov.personal)) {
        if (SHARED_CONTACT_FIELDS.has(k)) {
          if (!personal[k] && v) personal[k] = v;
          continue;
        }
        if (independent) {
          if (v !== null && v !== undefined) personal[k] = v;
        } else if (v !== null && v !== "") {
          personal[k] = v;
        }
      }
    }
    if (tr && tr.personal) {
      for (const [k, v] of Object.entries(tr.personal)) {
        if (v !== null && v !== "") personal[k] = v;
      }
    }

    const qr = m.qr || {};
    if (tr && tr.qrLabel) qr.label = tr.qrLabel;

    const layout = m.layout || {};
    let sections = Array.isArray(ov.sections) ? ov.sections.slice() : (m.sections || []);
    if (Array.isArray(ov.sections)) {
      const excluded = new Set(ov.excludedSharedSections || []);
      const baseShared = (m.sections || []).filter((s) => s && s.sharedAcrossPresets === true && !excluded.has(s.id));
      baseShared.forEach((bsec) => {
        const idx = sections.findIndex((s) => s && s.id === bsec.id);
        if (idx >= 0) sections[idx] = bsec;
        else sections.push(bsec);
      });
    }
    if (tr && tr.sections) {
      for (const sec of sections) {
        const st = tr.sections[sec.id];
        if (!st) continue;
        if (st.title) sec.title = st.title;
        if (st.atsTitle) sec.atsTitle = st.atsTitle;
        if (st.items) {
          for (const item of sec.items || []) {
            const it = st.items[item.id];
            if (!it) continue;
            ["title", "subtitle", "dates", "location", "bullets"].forEach((f) => {
              if (it[f] !== undefined && it[f] !== null) item[f] = it[f];
            });
          }
        }
      }
    }

    const skills = Array.isArray(ov.skills) ? ov.skills : (m.skills || []);
    if (tr && tr.skills) {
      for (const sk of skills) {
        const st = tr.skills[sk.id];
        if (!st) continue;
        ["name", "atsName", "category", "levelLabel"].forEach((f) => {
          if (st[f]) sk[f] = st[f];
        });
      }
    }

    if (lang === "es") {
      if (ov.headline) personal.headline = ov.headline;
      if (ov.summary) personal.summary = ov.summary;
    } else {
      const pTr = tr && tr.presets && tr.presets[presetId];
      if (pTr && pTr.headline) personal.headline = pTr.headline;
      else if (ov.headline) personal.headline = ov.headline;
      if (pTr && pTr.summary) personal.summary = pTr.summary;
      else if (ov.summary) personal.summary = ov.summary;
    }

    if (ov.layout) {
      Object.assign(layout, ov.layout);
    }

    const disabledSecs = new Set(ov.disabledSections || []);
    const disabledItems = new Set(ov.disabledItems || []);
    if (Array.isArray(ov.sectionOrder) && ov.sectionOrder.length) {
      const orderMap = new Map(ov.sectionOrder.map((id, i) => [id, i]));
      sections.sort((a, b) => (orderMap.has(a.id) ? orderMap.get(a.id) : 999) - (orderMap.has(b.id) ? orderMap.get(b.id) : 999));
    }

    const activeSections = [];
    for (const sec of sections) {
      if (sec.enabled === false || disabledSecs.has(sec.id)) continue;
      const items = (sec.items || []).filter((it) => it.enabled !== false && !disabledItems.has(it.id));
      if (!items.length) continue;
      activeSections.push({ ...sec, items });
    }

    const visOv = Array.isArray(ov.visualSkills) ? new Set(ov.visualSkills) : null;
    const atsOv = Array.isArray(ov.atsSkills) ? new Set(ov.atsSkills) : null;
    const activeSkills = skills
      .filter((sk) => sk.enabled !== false)
      .map((sk) => ({
        ...sk,
        showInVisual: visOv ? visOv.has(sk.id) : sk.showInVisual !== false,
        showInAts: atsOv ? atsOv.has(sk.id) : sk.showInAts !== false,
      }));

    return {
      lang,
      presetId,
      presetName: preset ? preset.name : "Base",
      personal,
      photo: m.photo || {},
      qr,
      layout,
      sections: activeSections,
      skills: activeSkills,
    };
  }

  /* ========================================================================
     UNDO STACK & AUTOSAVE
     ======================================================================== */
  function uid(prefix) {
    return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
  }

  function findSecById(secId) {
    const preset = getActivePreset();
    if (isIndependentPreset(preset)) {
      const excluded = new Set((preset.overrides && preset.overrides.excludedSharedSections) || []);
      if (!excluded.has(secId)) {
        const shared = getBaseSharedSections().find((s) => s.id === secId);
        if (shared) return shared;
      }
    }
    return getEditableSections().find((s) => s.id === secId) || null;
  }

  function findItemById(secId, itemId) {
    const sec = findSecById(secId);
    if (!sec || !Array.isArray(sec.items)) return null;
    return sec.items.find((it) => it.id === itemId) || null;
  }

  function findSkillById(skillId) {
    return getEditableSkills().find((sk) => sk.id === skillId) || null;
  }

  function attachHandleDrag(el, handleEl) {
    el.draggable = false;
    if (!handleEl) return;
    const disable = () => {
      el.draggable = false;
    };
    const enable = () => {
      el.draggable = true;
      document.addEventListener("pointerup", disable, { once: true });
      document.addEventListener("mouseup", disable, { once: true });
    };
    handleEl.addEventListener("pointerdown", enable);
    handleEl.addEventListener("mousedown", enable);
    el.addEventListener("dragend", disable);
  }

  function pushUndoSnapshot(undoGroup) {
    if (!state.master) return;
    const now = Date.now();
    if (undoGroup && state.lastUndoGroup === undoGroup && now - state.lastUndoAt < 1200 && state.undoStack.length) {
      state.lastUndoAt = now;
      return;
    }
    state.undoStack.push(JSON.stringify(state.master));
    if (state.undoStack.length > 30) state.undoStack.shift();
    state.lastUndoGroup = undoGroup || null;
    state.lastUndoAt = now;
    $("#btn-undo").disabled = state.undoStack.length === 0;
  }

  function undoLast() {
    if (!state.undoStack.length) return;
    const prev = JSON.parse(state.undoStack.pop());
    state.master = prev;
    state.lastUndoGroup = null;
    state.editRevision += 1;
    $("#btn-undo").disabled = state.undoStack.length === 0;
    renderAllEditors();
    refreshLivePreview();
    scheduleSave(true);
  }

  function setSaveBadge(status) {
    const el = $("#save-status");
    if (!el) return;
    el.textContent = "";
    if (status === "saving") {
      el.classList.add("saving");
      el.classList.remove("error");
      el.title = "Guardando cambios...";
    } else if (status === "error") {
      el.classList.remove("saving");
      el.classList.add("error");
      el.title = "Error al guardar";
    } else {
      el.classList.remove("saving", "error");
      el.title = "Sincronizado";
    }
  }

  function scheduleSave(immediate) {
    setSaveBadge("saving");
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(persistMasterToServer, immediate ? 50 : 350);
  }

  function schedulePreviewRefresh() {
    clearTimeout(state.previewTimer);
    state.previewTimer = setTimeout(() => {
      state.previewTimer = null;
      refreshLivePreview();
    }, 95);
  }

  async function persistMasterToServer() {
    if (!state.master) return;
    if (state.saveInFlight) {
      state.resaveNeeded = true;
      return;
    }
    state.saveInFlight = true;
    const sentRevision = state.editRevision;
    try {
      const backupLabel = state.pendingBackupLabel || "";
      const payloadBody = JSON.stringify({ master: state.master, backupLabel });
      const res = await fetch("/api/cv", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: payloadBody,
      });
      if (!res.ok) {
        let detail = `HTTP ${res.status}`;
        try {
          const payload = await res.json();
          if (payload && payload.error) {
            detail = payload.details && payload.details.length
              ? `${payload.error} ${payload.details.slice(0, 2).join(" ")}`
              : payload.error;
          }
        } catch (parseErr) {
          /* respuesta sin JSON */
        }
        throw new Error(detail);
      }
      const data = await res.json();
      // Nunca reemplazar state.master tras un autoguardado: eso rompe las
      // referencias de los editores abiertos y borra lo escrito mientras se guarda.
      if (data.backups) state.backups = data.backups;
      state.pendingBackupLabel = null;
      if (state.editRevision === sentRevision && !state.resaveNeeded) {
        setSaveBadge("saved");
      }
    } catch (err) {
      setSaveBadge("error");
      showToast(`No se pudo guardar el CV: ${escHtml(err.message)}`, true);
      console.error(err);
    } finally {
      state.saveInFlight = false;
      if (state.resaveNeeded || state.editRevision !== sentRevision) {
        state.resaveNeeded = false;
        scheduleSave(true);
      }
    }
  }

  function commitChange(mutatorFn, opts) {
    const { skipUndo = false, reRenderEditors = false, backupLabel = "", debouncePreview = false, undoGroup = null } = opts || {};
    if (!skipUndo) pushUndoSnapshot(undoGroup);
    mutatorFn();
    state.editRevision += 1;
    if (backupLabel) state.pendingBackupLabel = backupLabel;
    if (reRenderEditors) {
      state.lastUndoGroup = null;
      renderAllEditors();
    }
    if (debouncePreview && !reRenderEditors) {
      schedulePreviewRefresh();
    } else {
      clearTimeout(state.previewTimer);
      state.previewTimer = null;
      refreshLivePreview();
    }
    scheduleSave(false);
  }

  /* ========================================================================
     LIVE PREVIEW & AUTO-LAYOUT TELEMETRY
     ======================================================================== */
  function setPreviewMode(mode) {
    if (!["visual", "ats", "both"].includes(mode)) return;
    state.previewMode = mode;
    $$("#preview-mode-toggle .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.view === mode);
    });
  }

  function refreshLivePreview() {
    if (!state.master) return;
    const resolved = resolveClientCv();
    const payload = {
      cv: resolved,
      photoDataUri: state.photoDataUri,
      qrSvg: state.qrSvg,
      lang: resolved.lang,
    };

    const mode = state.previewMode;
    const colVis = $("#preview-col-visual");
    const colAts = $("#preview-col-ats");
    colVis.classList.toggle("hidden", mode === "ats");
    colAts.classList.toggle("hidden", mode === "visual");

    let primaryReport = null;
    if (mode !== "ats") {
      primaryReport = window.CVRenderer.render($("#stage-visual"), payload, "visual");
    }
    if (mode !== "visual") {
      const atsReport = window.CVRenderer.render($("#stage-ats"), payload, "ats");
      if (!primaryReport) primaryReport = atsReport;
    }

    state.lastReport = primaryReport;
    updateTelemetryBar(primaryReport);
    applyPreviewZoom();
    renderMinimap();
    renderAtsSkillsBox();
    renderLayoutDiagnostics();
  }

  function updateTelemetryBar(report) {
    if (!report) return;
    const geoNames = {
      sidebar: "Barra Lateral",
      banner: "Banner Industrial Superior",
      top_split: "Cabecera + 2 Columnas",
      "ats-linear": "ATS Lineal",
      "ats-two-col": "ATS 2 Columnas",
    };
    const badges = [
      `<span class="t-badge cyan">${report.pages} ${report.pages === 1 ? "Página" : "Páginas"}</span>`,
      `<span class="t-badge">${geoNames[report.geometry] || report.geometry}</span>`,
      `<span class="t-badge">Densidad: ${report.density}</span>`,
      `<span class="t-badge">Habilidades: ${report.skillStyle}</span>`,
    ];
    if (report.variant === "visual" && window.CVRenderer && state.master) {
      const CVR = window.CVRenderer;
      const layout = getEditableLayout();
      const pal = CVR.PALETTES.find((p) => p.id === CVR.safePalette(layout.palette));
      const font = CVR.FONTS.find((f) => f.id === CVR.safeFont(layout.fontFamily));
      if (report.template && report.template !== "auto" && report.templateName) {
        badges.push(`<span class="t-badge">Plantilla: ${report.templateName}</span>`);
      }
      if (pal) badges.push(`<span class="t-badge">Paleta: ${pal.name}</span>`);
      if (font) badges.push(`<span class="t-badge">Fuente: ${font.name}</span>`);
    } else if (report.variant === "ats" && window.CVRenderer && state.master) {
      const CVR = window.CVRenderer;
      const layout = getEditableLayout();
      const font = CVR.FONTS.find((f) => f.id === CVR.safeFont(layout.atsFontFamily || layout.fontFamily));
      if (report.atsTemplateName) {
        badges.push(`<span class="t-badge">ATS: ${report.atsTemplateName}</span>`);
      }
      if (font) badges.push(`<span class="t-badge">Fuente: ${font.name}</span>`);
    }
    if (report.overflowWarning) {
      badges.push(`<span class="t-badge warn">⚠ ${report.overflowWarning}</span>`);
    }
    $("#telemetry-badges").innerHTML = badges.join("");

    const occHtml = (report.occupancyByPage || [])
      .map((pct, idx) => {
        const high = pct >= 95 ? "high" : "";
        return `
          <div class="occ-meter">
            <span>Pág. ${idx + 1}: <strong>${pct}%</strong></span>
            <div class="occ-track"><div class="occ-fill ${high}" style="width:${Math.min(100, pct)}%"></div></div>
          </div>`;
      })
      .join("");
    $("#telemetry-occupancy").innerHTML = occHtml;

    $("#telemetry-decisions").textContent = (report.decisions || []).join(" · ");
  }

  function applyPreviewZoom() {
    const stage = $("#preview-stage");
    const mode = state.previewMode;
    const zoomPref = state.previewZoom;
    const pageW = getEditableLayout().paperSize === "a4" ? 794 : 816;

    let scale = 1;
    if (zoomPref === "fit") {
      const availW = stage.clientWidth - 48;
      const cols = mode === "both" ? 2 : 1;
      const targetPerCol = cols === 2 ? (availW - 24) / 2 : availW;
      scale = Math.max(0.42, Math.min(1, targetPerCol / pageW));
    } else {
      scale = Number(zoomPref) || 0.8;
    }

    [$("#stage-visual"), $("#stage-ats")].forEach((wrap) => {
      wrap.style.transform = `scale(${scale})`;
      const root = wrap.firstElementChild;
      if (root) {
        const totalH = root.scrollHeight;
        wrap.style.width = Math.round(pageW * scale) + "px";
        wrap.style.height = Math.round(totalH * scale) + "px";
      }
    });

    const zoomLbl = $("#minimap-zoom-label");
    if (zoomLbl) zoomLbl.textContent = `${Math.round(scale * 100)}%`;
    updateMinimapViewport();
  }

  function renderMinimap() {
    const canvas = $("#minimap-canvas");
    if (!canvas) return;
    const activeWrap = state.previewMode === "ats" ? $("#stage-ats") : $("#stage-visual");
    const firstPage = activeWrap ? activeWrap.querySelector(".cv-page") : null;
    if (!firstPage) {
      canvas.innerHTML = "";
      return;
    }
    const pageW = firstPage.offsetWidth || 816;
    const pageH = firstPage.offsetHeight || 1054;
    const minimapBox = $("#preview-minimap");
    const sizeMode = (minimapBox && minimapBox.dataset.size) || "md";
    const boxDims = sizeMode === "lg" ? [236, 286] : sizeMode === "md" ? [186, 224] : [140, 168];
    const miniScale = Math.min(boxDims[0] / pageW, boxDims[1] / pageH);
    const cloneSheet = activeWrap.firstElementChild.cloneNode(true);
    cloneSheet.style.width = `${pageW}px`;
    cloneSheet.style.transform = `scale(${miniScale})`;
    cloneSheet.style.transformOrigin = "top left";
    canvas.innerHTML = "";
    canvas.style.width = `${Math.round(pageW * miniScale)}px`;
    canvas.style.height = `${Math.round(pageH * miniScale)}px`;
    canvas.style.overflow = "hidden";
    canvas.appendChild(cloneSheet);
    updateMinimapViewport();
  }

  function updateMinimapViewport() {
    const stage = $("#preview-stage");
    const body = $("#minimap-body");
    const canvas = $("#minimap-canvas");
    const vp = $("#minimap-viewport");
    if (!stage || !body || !canvas || !vp) return;
    const cw = canvas.offsetWidth || 112;
    const ch = canvas.offsetHeight || 144;
    const scrollW = Math.max(1, stage.scrollWidth);
    const scrollH = Math.max(1, stage.scrollHeight);
    const viewW = Math.min(1, stage.clientWidth / scrollW);
    const viewH = Math.min(1, stage.clientHeight / scrollH);
    const topRatio = stage.scrollTop / scrollH;
    const leftRatio = stage.scrollLeft / scrollW;
    const offsetX = canvas.offsetLeft;
    const offsetY = canvas.offsetTop;
    vp.style.left = `${Math.round(offsetX + leftRatio * cw)}px`;
    vp.style.top = `${Math.round(offsetY + topRatio * ch)}px`;
    vp.style.width = `${Math.max(18, Math.round(viewW * cw))}px`;
    vp.style.height = `${Math.max(16, Math.round(viewH * ch))}px`;
  }

  /* ========================================================================
     RENDER EDITORS
     ======================================================================== */
  function renderTopToolbar() {
    const m = state.master;
    const sel = $("#preset-select");
    sel.innerHTML = (m.presets || [])
      .map((p) => `<option value="${escHtml(p.id)}" ${p.id === m.activePresetId ? "selected" : ""}>${escHtml(p.name)}</option>`)
      .join("");
    $("#btn-del-preset").disabled = (m.presets || []).length <= 1 || m.activePresetId === "preset-integral";
    const renameBtn = $("#btn-rename-preset");
    if (renameBtn) renameBtn.disabled = !getActivePreset();

    const lang = getActiveLang();
    $$("[data-lang]").forEach((btn) => btn.classList.toggle("active", btn.dataset.lang === lang));
    $("#lang-banner").classList.toggle("hidden", lang === "es");
    const langNameEl = $("#lang-banner-name");
    if (langNameEl) {
      langNameEl.textContent = lang === "pt" ? "Portugués (PT)" : "Inglés (EN)";
    }
  }

  function getPersonalFieldValue(field) {
    const lang = getActiveLang();
    const preset = getActivePreset();
    const ov = (preset && preset.overrides) || {};
    const independent = isIndependentPreset(preset);

    if (SHARED_CONTACT_FIELDS.has(field)) {
      if (lang !== "es" && field === "location" && !independent) {
        const tr = (state.master.translations && state.master.translations[lang] && state.master.translations[lang].personal) || {};
        if (tr[field]) return tr[field];
      }
      return (state.master.personal && state.master.personal[field]) || "";
    }

    if (independent) {
      if (ov.personal && ov.personal[field] !== undefined && ov.personal[field] !== null) {
        return ov.personal[field];
      }
      if ((field === "headline" || field === "summary") && ov[field]) {
        return ov[field];
      }
      return (state.master.personal && state.master.personal[field]) || "";
    }

    if (field === "headline" || field === "summary") {
      if (lang !== "es") {
        const tr = (state.master.translations && state.master.translations[lang]) || {};
        const pTr = (tr.presets && preset && tr.presets[preset.id]) || {};
        if (pTr[field]) return pTr[field];
        if (tr.personal && tr.personal[field]) return tr.personal[field];
      } else if (ov[field]) {
        return ov[field];
      }
    }
    if (lang !== "es") {
      const tr = (state.master.translations && state.master.translations[lang] && state.master.translations[lang].personal) || {};
      if (tr[field]) return tr[field];
    }
    return (state.master.personal && state.master.personal[field]) || "";
  }

  function setPersonalFieldValue(field, val) {
    const lang = getActiveLang();
    const preset = getActivePreset();
    const isCustomPreset = preset && preset.id !== "preset-integral";
    const independent = isIndependentPreset(preset);

    if (SHARED_CONTACT_FIELDS.has(field)) {
      if (lang !== "es" && field === "location" && !independent) {
        const en = ensureEnNode();
        if (!en.personal) en.personal = {};
        en.personal[field] = val;
        return;
      }
      state.master.personal[field] = val;
      return;
    }

    if (independent) {
      const ov = ensureIndependentPresetStorage(preset);
      ov.personal[field] = val;
      if (field === "headline" || field === "summary") {
        ov[field] = val;
      }
      return;
    }

    if ((field === "headline" || field === "summary") && isCustomPreset) {
      if (lang !== "es") {
        const en = ensureEnNode();
        if (!en.presets) en.presets = {};
        if (!en.presets[preset.id]) en.presets[preset.id] = {};
        en.presets[preset.id][field] = val;
      } else {
        preset.overrides[field] = val;
      }
      return;
    }

    if (lang !== "es" && ["headline", "summary", "location"].includes(field)) {
      const en = ensureEnNode();
      if (!en.personal) en.personal = {};
      en.personal[field] = val;
      return;
    }
    state.master.personal[field] = val;
  }

  function renderProfileTab() {
    const m = state.master;
    const preset = getActivePreset();
    const isBase = isBasePreset(preset);
    const isCustomPreset = preset && preset.id !== "preset-integral";
    const independent = isIndependentPreset(preset);

    const topRestructureBtn = $("#btn-restructure-preset");
    if (topRestructureBtn) {
      topRestructureBtn.classList.toggle("hidden", !isCustomPreset);
      topRestructureBtn.onclick = () => {
        if (typeof window.__openEnfoqueRestructureWizard === "function") {
          window.__openEnfoqueRestructureWizard();
        }
      };
    }

    const pb = $("#preset-banner");
    const isBannerDismissed = localStorage.getItem(PRESET_BANNER_DISMISSED_KEY) === "1";
    if (isBannerDismissed) {
      pb.classList.add("hidden");
      pb.innerHTML = "";
    } else {
      pb.classList.remove("hidden");
      let msg = "";
      if (isBase) {
        msg = `<span><strong>${escHtml((preset && preset.name) || "Enfoque Base")}</strong> — Funciona como tu CV completo y define los <strong>datos de contacto</strong> más las secciones marcadas con <strong>🔗 Repetir en todos los enfoques</strong>.</span>`;
      } else if (independent) {
        msg = `<span>Enfoque independiente: <strong>${escHtml(preset.name)}</strong> — Titular, resumen, secciones propias, habilidades y diseño no alteran tu CV base (el contacto y secciones 🔗 se heredan del Base).</span>`;
      } else {
        msg = `<span>Enfoque activo: <strong>${escHtml(preset.name)}</strong> — El Titular y Resumen que edites aquí son propios de este enfoque.</span>`;
      }
      pb.innerHTML = `${msg}
        <div class="btn-row">
          <button type="button" id="btn-rename-preset-banner" class="link-btn">✎ Renombrar</button>
          ${isCustomPreset ? '<button type="button" id="btn-restructure-preset-banner" class="link-btn">✨ Reestructurar con IA</button>' : ""}
          ${!isBase && !independent ? '<button type="button" id="btn-reset-preset-text" class="link-btn">Usar texto base</button>' : ""}
        </div>
        <button type="button" id="btn-dismiss-preset-banner" class="preset-banner-close" title="Ocultar este aviso" aria-label="Ocultar este aviso">✕</button>`;
      $("#btn-dismiss-preset-banner").onclick = () => {
        localStorage.setItem(PRESET_BANNER_DISMISSED_KEY, "1");
        pb.classList.add("hidden");
      };
      $("#btn-rename-preset-banner").onclick = () => {
        const topBtn = $("#btn-rename-preset");
        if (topBtn) topBtn.click();
      };
      if ($("#btn-restructure-preset-banner")) {
        $("#btn-restructure-preset-banner").onclick = () => {
          if (typeof window.__openEnfoqueRestructureWizard === "function") {
            window.__openEnfoqueRestructureWizard();
          }
        };
      }
      if ($("#btn-reset-preset-text")) {
        $("#btn-reset-preset-text").onclick = () => {
          commitChange(() => {
            preset.overrides.headline = null;
            preset.overrides.summary = null;
          }, { reRenderEditors: true });
        };
      }
    }

    $("#headline-scope-badge").textContent = independent
      ? `Independiente: ${preset.name}`
      : isCustomPreset
        ? `Preset: ${preset.name}`
        : "Base";
    $("#inp-fullName").value = getPersonalFieldValue("fullName");
    $("#inp-headline").value = getPersonalFieldValue("headline");
    $("#inp-phone").value = getPersonalFieldValue("phone");
    $("#inp-email").value = getPersonalFieldValue("email");
    $("#inp-location").value = getPersonalFieldValue("location");
    $("#inp-website").value = getPersonalFieldValue("website");
    $("#inp-linkedin").value = getPersonalFieldValue("linkedin");
    $("#inp-summary").value = getPersonalFieldValue("summary");
    $("#summary-counter").textContent = `${$("#inp-summary").value.length} caracteres`;

    const liLow = $("#inp-linkedin").value.toLowerCase();
    $("#linkedin-warn").classList.toggle(
      "hidden",
      !["shorturl.at", "bit.ly", "tinyurl.com", "t.co/"].some((s) => liLow.includes(s))
    );

    // Photo
    const pCfg = m.photo || {};
    $("#chk-photo-enabled").checked = pCfg.enabled !== false;
    $("#sel-photo-shape").value = pCfg.shape || "square";
    $("#rng-photo-zoom").value = pCfg.zoom || 1.0;
    $("#val-photo-zoom").textContent = `${Number(pCfg.zoom || 1).toFixed(2)}x`;
    $("#rng-photo-x").value = pCfg.offsetX || 0;
    $("#val-photo-x").textContent = pCfg.offsetX || 0;
    $("#rng-photo-y").value = pCfg.offsetY || 0;
    $("#val-photo-y").textContent = pCfg.offsetY || 0;

    if (pCfg.enabled !== false && state.photoDataUri) {
      $("#photo-preview-thumb").src = state.photoDataUri;
    } else {
      $("#photo-preview-thumb").removeAttribute("src");
    }
    const pi = state.photoInfo || {};
    const resEl = $("#photo-res-badge");
    if (pCfg.enabled !== false && pi.exists && state.photoDataUri) {
      resEl.textContent = `${pi.width}×${pi.height}px (${pi.sizeKb} KB)` + (pi.lowResWarning ? " · ⚠ Baja resolución" : "");
      resEl.classList.toggle("warn", !!pi.lowResWarning);
    } else {
      resEl.classList.remove("warn");
      resEl.textContent = "Sin foto";
    }

    // QR
    const qrCfg = m.qr || {};
    $("#chk-qr-enabled").checked = !!qrCfg.enabled;
    $("#inp-qr-url").value = qrCfg.url || "";
    const lang = getActiveLang();
    $("#inp-qr-label").value =
      lang !== "es" && m.translations && m.translations[lang] && m.translations[lang].qrLabel
        ? m.translations[lang].qrLabel
        : qrCfg.label || "";
    $("#qr-mini-preview").innerHTML = state.qrSvg || "<span class=\"muted-small\">Sin URL</span>";
  }

  function getSecText(sec, field) {
    const lang = getActiveLang();
    if (!isIndependentPreset() && lang === "en") {
      const st = state.master.translations?.en?.sections?.[sec.id];
      if (st && st[field]) return st[field];
    }
    return sec[field] || "";
  }

  function setSecText(sec, field, val) {
    if (!isIndependentPreset() && getActiveLang() === "en") {
      const en = ensureEnNode();
      if (!en.sections[sec.id]) en.sections[sec.id] = { items: {} };
      en.sections[sec.id][field] = val;
    } else {
      sec[field] = val;
    }
  }

  function getItemField(secId, item, field) {
    if (!isIndependentPreset() && getActiveLang() === "en") {
      const it = state.master.translations?.en?.sections?.[secId]?.items?.[item.id];
      if (it && it[field] !== undefined && it[field] !== null) return it[field];
    }
    return item[field];
  }

  function setItemField(secId, item, field, val) {
    if (!isIndependentPreset() && getActiveLang() === "en" && ["title", "subtitle", "dates", "location", "bullets"].includes(field)) {
      const en = ensureEnNode();
      if (!en.sections[secId]) en.sections[secId] = { items: {} };
      if (!en.sections[secId].items) en.sections[secId].items = {};
      if (!en.sections[secId].items[item.id]) en.sections[secId].items[item.id] = {};
      en.sections[secId].items[item.id][field] = val;
    } else {
      item[field] = val;
    }
  }

  function parseDateSortScore(datesStr) {
    const txt = String(datesStr || "").toLowerCase();
    const isCurr = ["actualidad", "present", "presente", "hoy", "current"].some((k) => txt.includes(k));
    const matches = Array.from(txt.matchAll(/(?:(\d{1,2})[/\-])?(\d{4})/g));
    if (!matches.length) return isCurr ? 999912 : 0;
    const last = matches[matches.length - 1];
    const y = isCurr ? 9999 : Number(last[2]);
    const m = isCurr ? 12 : Number(last[1] || 12);
    return y * 100 + m;
  }

  let _pendingSharedConflict = null;

  function findSharedSectionConflicts(baseSec) {
    if (!baseSec || !state.master) return [];
    const baseType = String(baseSec.type || "").toLowerCase();
    const baseTitle = String(baseSec.title || "").trim().toLowerCase();
    const conflicts = [];
    (state.master.presets || []).forEach((p) => {
      if (!p || p.id === "preset-integral" || !isIndependentPreset(p)) return;
      const ov = p.overrides || {};
      const excluded = new Set(ov.excludedSharedSections || []);
      if (excluded.has(baseSec.id)) return;
      const matches = (ov.sections || []).filter((ls) => {
        if (!ls || ls.id === baseSec.id) return false;
        const lType = String(ls.type || "").toLowerCase();
        if (baseType && baseType !== "custom") return lType === baseType;
        return String(ls.title || "").trim().toLowerCase() === baseTitle;
      });
      if (matches.length) {
        conflicts.push({ preset: p, localSectionIds: matches.map((m) => m.id), localTitles: matches.map((m) => m.title || m.type) });
      }
    });
    return conflicts;
  }

  function applySharedSectionChoice(baseSecId, conflicts, choice) {
    const baseSec = (state.master.sections || []).find((s) => s && s.id === baseSecId);
    if (!baseSec) return;
    commitChange(() => {
      baseSec.sharedAcrossPresets = true;
      (state.master.presets || []).forEach((p) => {
        if (!p || !p.overrides) return;
        const excl = Array.isArray(p.overrides.excludedSharedSections) ? p.overrides.excludedSharedSections : [];
        p.overrides.excludedSharedSections = excl.filter((id) => id !== baseSecId);
      });
      if (choice === "replace") {
        conflicts.forEach(({ preset, localSectionIds }) => {
          if (preset.overrides && Array.isArray(preset.overrides.sections)) {
            const rm = new Set(localSectionIds);
            preset.overrides.sections = preset.overrides.sections.filter((s) => !rm.has(s.id));
          }
        });
      } else if (choice === "keep_local") {
        conflicts.forEach(({ preset }) => {
          if (!preset.overrides) preset.overrides = {};
          const excl = new Set(preset.overrides.excludedSharedSections || []);
          excl.add(baseSecId);
          preset.overrides.excludedSharedSections = Array.from(excl);
        });
      }
    }, { reRenderEditors: true });
    showToast(`Sección <strong>${escHtml(baseSec.title || "Sección")}</strong> marcada como compartida.`);
  }

  function handleEnableSharedSection(secId) {
    const baseSec = (state.master.sections || []).find((s) => s && s.id === secId);
    if (!baseSec) return;
    const conflicts = findSharedSectionConflicts(baseSec);
    if (!conflicts.length) {
      applySharedSectionChoice(secId, [], "keep_both");
      return;
    }
    _pendingSharedConflict = { secId, conflicts };
    const summary = $("#shared-conflict-summary");
    const listEl = $("#shared-conflict-list");
    if (summary) {
      summary.innerHTML = `La sección <strong>${escHtml(baseSec.title || secId)}</strong> ya tiene una versión equivalente en ${conflicts.length} enfoque(s) existente(s):`;
    }
    if (listEl) {
      listEl.innerHTML = conflicts
        .map((c) => `<div>• <strong>${escHtml(c.preset.name)}</strong> (${escHtml(c.localTitles.join(", "))})</div>`)
        .join("");
    }
    const defRadio = document.querySelector('input[name="shared-conflict-choice"][value="replace"]');
    if (defRadio) defRadio.checked = true;
    const modal = $("#modal-shared-section-conflict");
    if (modal) modal.classList.remove("hidden");
  }

  function renderSectionsTab() {
    const container = $("#sections-container");
    const activePreset = getActivePreset();
    const onBase = isBasePreset(activePreset);
    const onIndependent = isIndependentPreset(activePreset);
    const sections = getEditableSectionsView();
    container.innerHTML = "";

    sections.forEach((sec, sIdx) => {
      const secId = sec.id;
      const isSharedChild = onIndependent && isSharedBaseSectionId(secId);
      const card = document.createElement("div");
      const isCollapsed = state.collapsedSections.has(secId);
      card.className = `section-card ${isCollapsed ? "collapsed" : ""}`;
      card.dataset.secIndex = sIdx;
      card.dataset.secId = secId;

      const secTitle = getSecText(sec, "title");
      const secAtsTitle = getSecText(sec, "atsTitle") || secTitle;
      const sharedHeadBadge = isSharedChild
        ? `<span class="sec-shared-badge" title="Sección sincronizada con el Enfoque Base">🔗 Enfoque Base</span>`
        : onBase && sec.sharedAcrossPresets
          ? `<span class="sec-shared-badge" title="Se repite automáticamente en todos los enfoques">🔗 Compartida</span>`
          : "";
      const sharedBannerHtml = onBase
        ? `<div class="sec-shared-bar">
            <label class="switch-inline">
              <input type="checkbox" class="sec-shared-chk" ${sec.sharedAcrossPresets ? "checked" : ""}>
              <span>🔗 Repetir esta sección en todos los enfoques</span>
            </label>
          </div>`
        : isSharedChild
          ? `<div class="sec-shared-bar">
              <span>🔗 Sección compartida desde el <strong>Enfoque Base</strong>: cualquier cambio aquí se actualiza en todos los enfoques.</span>
            </div>`
          : "";

      card.innerHTML = `
        <div class="section-head">
          <span class="drag-handle sec-drag-handle" title="Arrastra desde aquí para reordenar sección">⋮⋮</span>
          <input type="checkbox" class="sec-enable" ${sec.enabled !== false ? "checked" : ""} title="Activar/desactivar sección">
          <span class="section-head-title">${escHtml(secTitle)} (${(sec.items || []).length})</span>
          ${sharedHeadBadge}
          <button type="button" class="icon-btn sec-sort-date" title="Ordenar ítems por fecha más reciente">⇅</button>
          <button type="button" class="icon-btn sec-collapse" title="Colapsar/Expandir">${isCollapsed ? "▸" : "▾"}</button>
          <button type="button" class="icon-btn danger sec-del" title="${isSharedChild ? "Quitar de este enfoque" : "Eliminar sección"}">✕</button>
        </div>
        <div class="section-body">
          ${sharedBannerHtml}
          <div class="form-grid">
            <div class="field">
              <label>Título Visual</label>
              <input type="text" class="sec-title-inp" value="${escHtml(secTitle)}">
            </div>
            <div class="field">
              <label>Título ATS</label>
              <input type="text" class="sec-atstitle-inp" value="${escHtml(secAtsTitle)}">
            </div>
            <div class="field span-2">
              <label>Afinidad de Zona (Auto-Layout)</label>
              <select class="sec-zone-sel">
                <option value="main" ${sec.zoneAffinity === "main" ? "selected" : ""}>Principal (cuerpo amplio)</option>
                <option value="flexible" ${sec.zoneAffinity === "flexible" ? "selected" : ""}>Flexible (puede migrar a barra lateral)</option>
                <option value="sidebar" ${sec.zoneAffinity === "sidebar" ? "selected" : ""}>Barra Lateral</option>
              </select>
            </div>
          </div>
          <div class="items-wrap"></div>
          <button type="button" class="secondary-btn add-item-btn">+ Agregar Ítem a ${escHtml(secTitle)}</button>
        </div>`;

      // Section drag & drop (solo desde la manilla .sec-drag-handle para no bloquear selección de texto)
      attachHandleDrag(card, card.querySelector(".sec-drag-handle"));
      card.addEventListener("dragstart", (e) => {
        if (e.target.closest(".item-card") || e.target.closest("input, textarea, select, button, option, label")) {
          if (!e.target.closest(".item-card")) e.preventDefault();
          return;
        }
        state.dragCtx = { kind: "section", secId };
        e.dataTransfer.effectAllowed = "move";
      });
      card.addEventListener("dragover", (e) => {
        if (state.dragCtx && state.dragCtx.kind === "section") {
          e.preventDefault();
          card.classList.add("drag-over");
        }
      });
      card.addEventListener("dragleave", () => card.classList.remove("drag-over"));
      card.addEventListener("drop", (e) => {
        card.classList.remove("drag-over");
        if (!state.dragCtx || state.dragCtx.kind !== "section") return;
        e.preventDefault();
        const fromId = state.dragCtx.secId;
        state.dragCtx = null;
        if (fromId === secId) return;
        commitChange(() => {
          const arr = getEditableSections();
          const from = arr.findIndex((s) => s.id === fromId);
          const to = arr.findIndex((s) => s.id === secId);
          if (from < 0 || to < 0 || from === to) return;
          const [moved] = arr.splice(from, 1);
          arr.splice(to, 0, moved);
        }, { reRenderEditors: true });
      });

      card.querySelector(".sec-enable").onchange = (e) => {
        commitChange(() => {
          const liveSec = findSecById(secId);
          if (liveSec) liveSec.enabled = e.target.checked;
        });
      };
      card.querySelector(".sec-collapse").onclick = () => {
        if (state.collapsedSections.has(secId)) state.collapsedSections.delete(secId);
        else state.collapsedSections.add(secId);
        renderSectionsTab();
      };
      card.querySelector(".sec-sort-date").onclick = () => {
        commitChange(() => {
          const liveSec = findSecById(secId);
          if (liveSec && Array.isArray(liveSec.items)) {
            liveSec.items.sort((a, b) => parseDateSortScore(b.dates) - parseDateSortScore(a.dates));
          }
        }, { reRenderEditors: true });
      };
      if (card.querySelector(".sec-shared-chk")) {
        card.querySelector(".sec-shared-chk").onchange = (e) => {
          const checked = e.target.checked;
          if (checked) {
            e.target.checked = false; // se confirma al resolver (o aplicar directo si no hay conflicto)
            handleEnableSharedSection(secId);
          } else {
            commitChange(() => {
              const liveSec = (state.master.sections || []).find((s) => s && s.id === secId);
              if (liveSec) liveSec.sharedAcrossPresets = false;
            }, { reRenderEditors: true });
          }
        };
      }
      card.querySelector(".sec-del").onclick = () => {
        const liveSec = findSecById(secId);
        const title = liveSec ? getSecText(liveSec, "title") : secTitle;
        if (isSharedChild) {
          if (!confirm(`¿Quitar la sección compartida "${title}" solo de este enfoque? Seguirá disponible en el Enfoque Base y los demás enfoques.`)) return;
          commitChange(() => {
            const ov = ensureIndependentPresetStorage(activePreset);
            const excl = new Set(ov.excludedSharedSections || []);
            excl.add(secId);
            ov.excludedSharedSections = Array.from(excl);
          }, { reRenderEditors: true, backupLabel: "unlink_shared_section" });
          return;
        }
        if (!confirm(`¿Eliminar la sección "${title}"?`)) return;
        commitChange(() => {
          const arr = getEditableSections();
          const idx = arr.findIndex((s) => s.id === secId);
          if (idx >= 0) arr.splice(idx, 1);
        }, { reRenderEditors: true, backupLabel: "delete_section" });
      };
      card.querySelector(".sec-title-inp").oninput = (e) => {
        const val = e.target.value;
        commitChange(() => {
          const liveSec = findSecById(secId);
          if (!liveSec) return;
          setSecText(liveSec, "title", val);
          card.querySelector(".section-head-title").textContent = `${val} (${(liveSec.items || []).length})`;
          const addBtn = card.querySelector(".add-item-btn");
          if (addBtn) addBtn.textContent = `+ Agregar Ítem a ${val}`;
        }, { debouncePreview: true, undoGroup: `sec:${secId}:title` });
      };
      card.querySelector(".sec-atstitle-inp").oninput = (e) => {
        const val = e.target.value;
        commitChange(() => {
          const liveSec = findSecById(secId);
          if (liveSec) setSecText(liveSec, "atsTitle", val);
        }, { debouncePreview: true, undoGroup: `sec:${secId}:atsTitle` });
      };
      card.querySelector(".sec-zone-sel").onchange = (e) => {
        const val = e.target.value;
        commitChange(() => {
          const liveSec = findSecById(secId);
          if (liveSec) liveSec.zoneAffinity = val;
        });
      };
      card.querySelector(".add-item-btn").onclick = () => {
        const newItemId = uid("item");
        state.collapsedSections.delete(secId);
        state.pendingFocusTarget = { secId, itemId: newItemId };
        commitChange(() => {
          const liveSec = findSecById(secId);
          if (!liveSec) return;
          if (!Array.isArray(liveSec.items)) liveSec.items = [];
          liveSec.items.push({
            id: newItemId,
            enabled: true,
            title: "Nuevo Registro",
            subtitle: liveSec.type === "education" ? "Institución / Casa de Estudios" : "Empresa / Institución",
            dates: "2026",
            location: "",
            url: "",
            tags: [],
            bullets: liveSec.type === "education" || liveSec.type === "certifications" ? [] : ["Descripción o logro principal medible."],
          });
        }, { reRenderEditors: true });
      };

      const itemsWrap = card.querySelector(".items-wrap");
      const secItems = sec.items || [];
      secItems.forEach((item, iIdx) => {
        const itemId = item.id;
        const itemEl = document.createElement("div");
        itemEl.className = "item-card";
        itemEl.dataset.itemId = itemId;
        itemEl.style.marginBottom = "8px";

        const itTitle = getItemField(secId, item, "title") || "";
        const itSub = getItemField(secId, item, "subtitle") || "";
        const itDates = getItemField(secId, item, "dates") || "";
        const itBullets = getItemField(secId, item, "bullets") || [];
        const itTags = (item.tags || []).join(", ");

        itemEl.innerHTML = `
          <div class="item-head">
            <span class="drag-handle item-drag-handle" title="Arrastra desde aquí para reordenar ítem">⋮⋮</span>
            <input type="checkbox" class="it-enable" ${item.enabled !== false ? "checked" : ""}>
            <strong>${escHtml(itTitle)}</strong>
            <button type="button" class="icon-btn it-up" ${iIdx === 0 ? "disabled" : ""} title="Subir ítem">↑</button>
            <button type="button" class="icon-btn it-dn" ${iIdx === secItems.length - 1 ? "disabled" : ""} title="Bajar ítem">↓</button>
            <button type="button" class="icon-btn danger it-del" title="Eliminar ítem">✕</button>
          </div>
          <div class="form-grid">
            <div class="field span-2">
              <label>Título / Cargo / Grado</label>
              <input type="text" class="it-title" value="${escHtml(itTitle)}">
            </div>
            <div class="field">
              <label>Empresa / Institución</label>
              <input type="text" class="it-sub" value="${escHtml(itSub)}">
            </div>
            <div class="field">
              <label>Fechas</label>
              <input type="text" class="it-dates" value="${escHtml(itDates)}">
            </div>
            <div class="field">
              <label>Enlace URL (opcional)</label>
              <input type="text" class="it-url" value="${escHtml(item.url || "")}" placeholder="https://...">
            </div>
            <div class="field">
              <label>Tags (separados por coma)</label>
              <input type="text" class="it-tags" value="${escHtml(itTags)}" placeholder="SolidWorks, DFM">
            </div>
            <div class="field span-2">
              <label>Viñetas (1 línea = 1 viñeta)</label>
              <textarea class="it-bullets" rows="${sec.type === "education" ? 2 : 3}">${escHtml(itBullets.join("\n"))}</textarea>
            </div>
          </div>`;

        attachHandleDrag(itemEl, itemEl.querySelector(".item-drag-handle"));
        itemEl.addEventListener("dragstart", (e) => {
          if (e.target.closest("input, textarea, select, button, option, label")) {
            e.preventDefault();
            return;
          }
          e.stopPropagation();
          state.dragCtx = { kind: "item", secId, itemId };
          e.dataTransfer.effectAllowed = "move";
        });
        itemEl.addEventListener("dragover", (e) => {
          if (state.dragCtx && state.dragCtx.kind === "item" && state.dragCtx.secId === secId) {
            e.preventDefault();
            itemEl.classList.add("drag-over");
          }
        });
        itemEl.addEventListener("dragleave", () => itemEl.classList.remove("drag-over"));
        itemEl.addEventListener("drop", (e) => {
          itemEl.classList.remove("drag-over");
          if (!state.dragCtx || state.dragCtx.kind !== "item" || state.dragCtx.secId !== secId) return;
          e.preventDefault();
          e.stopPropagation();
          const fromId = state.dragCtx.itemId;
          state.dragCtx = null;
          if (fromId === itemId) return;
          commitChange(() => {
            const liveSec = findSecById(secId);
            const arr = liveSec && Array.isArray(liveSec.items) ? liveSec.items : [];
            const from = arr.findIndex((it) => it.id === fromId);
            const to = arr.findIndex((it) => it.id === itemId);
            if (from < 0 || to < 0 || from === to) return;
            const [moved] = arr.splice(from, 1);
            arr.splice(to, 0, moved);
          }, { reRenderEditors: true });
        });

        itemEl.querySelector(".it-enable").onchange = (e) => {
          const checked = e.target.checked;
          commitChange(() => {
            const liveItem = findItemById(secId, itemId);
            if (liveItem) liveItem.enabled = checked;
          });
        };
        itemEl.querySelector(".it-up").onclick = () => {
          commitChange(() => {
            const liveSec = findSecById(secId);
            const arr = liveSec && Array.isArray(liveSec.items) ? liveSec.items : [];
            const idx = arr.findIndex((it) => it.id === itemId);
            if (idx > 0) [arr[idx - 1], arr[idx]] = [arr[idx], arr[idx - 1]];
          }, { reRenderEditors: true });
        };
        itemEl.querySelector(".it-dn").onclick = () => {
          commitChange(() => {
            const liveSec = findSecById(secId);
            const arr = liveSec && Array.isArray(liveSec.items) ? liveSec.items : [];
            const idx = arr.findIndex((it) => it.id === itemId);
            if (idx >= 0 && idx < arr.length - 1) [arr[idx + 1], arr[idx]] = [arr[idx], arr[idx + 1]];
          }, { reRenderEditors: true });
        };
        itemEl.querySelector(".it-del").onclick = () => {
          commitChange(() => {
            const liveSec = findSecById(secId);
            const arr = liveSec && Array.isArray(liveSec.items) ? liveSec.items : [];
            const idx = arr.findIndex((it) => it.id === itemId);
            if (idx >= 0) arr.splice(idx, 1);
          }, { reRenderEditors: true, backupLabel: "delete_item" });
        };
        itemEl.querySelector(".it-title").oninput = (e) => {
          const val = e.target.value;
          commitChange(() => {
            const liveItem = findItemById(secId, itemId);
            if (!liveItem) return;
            setItemField(secId, liveItem, "title", val);
            itemEl.querySelector(".item-head strong").textContent = val || "Sin título";
          }, { debouncePreview: true, undoGroup: `item:${secId}:${itemId}:title` });
        };
        itemEl.querySelector(".it-sub").oninput = (e) => {
          const val = e.target.value;
          commitChange(() => {
            const liveItem = findItemById(secId, itemId);
            if (liveItem) setItemField(secId, liveItem, "subtitle", val);
          }, { debouncePreview: true, undoGroup: `item:${secId}:${itemId}:sub` });
        };
        itemEl.querySelector(".it-dates").oninput = (e) => {
          const val = e.target.value;
          commitChange(() => {
            const liveItem = findItemById(secId, itemId);
            if (liveItem) setItemField(secId, liveItem, "dates", val);
          }, { debouncePreview: true, undoGroup: `item:${secId}:${itemId}:dates` });
        };
        itemEl.querySelector(".it-url").oninput = (e) => {
          const val = e.target.value.trim();
          commitChange(() => {
            const liveItem = findItemById(secId, itemId);
            if (liveItem) liveItem.url = val;
          }, { debouncePreview: true, undoGroup: `item:${secId}:${itemId}:url` });
        };
        itemEl.querySelector(".it-tags").oninput = (e) => {
          const val = e.target.value;
          commitChange(() => {
            const liveItem = findItemById(secId, itemId);
            if (liveItem) liveItem.tags = val.split(",").map((t) => t.trim()).filter(Boolean);
          }, { debouncePreview: true, undoGroup: `item:${secId}:${itemId}:tags` });
        };
        itemEl.querySelector(".it-bullets").oninput = (e) => {
          const val = e.target.value;
          commitChange(() => {
            const liveItem = findItemById(secId, itemId);
            if (!liveItem) return;
            const lines = val
              .split("\n")
              .map((l) => l.replace(/^[•\-*·▪]+\s*/, "").trim())
              .filter(Boolean);
            setItemField(secId, liveItem, "bullets", lines);
          }, { debouncePreview: true, undoGroup: `item:${secId}:${itemId}:bullets` });
        };

        itemsWrap.appendChild(itemEl);

        if (state.pendingFocusTarget && state.pendingFocusTarget.secId === secId && state.pendingFocusTarget.itemId === itemId) {
          state.pendingFocusTarget = null;
          setTimeout(() => {
            const inp = itemEl.querySelector(".it-title");
            itemEl.scrollIntoView({ block: "nearest", behavior: "smooth" });
            if (inp) {
              inp.focus();
              inp.select();
            }
          }, 0);
        }
      });

      container.appendChild(card);
    });
  }

  function getSkillField(sk, field) {
    if (!isIndependentPreset() && getActiveLang() === "en") {
      const st = state.master.translations?.en?.skills?.[sk.id];
      if (st && st[field]) return st[field];
    }
    return sk[field] || "";
  }

  function setSkillField(sk, field, val) {
    if (!isIndependentPreset() && getActiveLang() === "en" && ["name", "atsName", "category", "levelLabel"].includes(field)) {
      const en = ensureEnNode();
      if (!en.skills[sk.id]) en.skills[sk.id] = {};
      en.skills[sk.id][field] = val;
    } else {
      sk[field] = val;
    }
  }

  function renderSkillsTab() {
    const container = $("#skills-container");
    const skills = getEditableSkills();
    container.innerHTML = "";

    skills.forEach((sk, idx) => {
      const skId = sk.id;
      const el = document.createElement("div");
      el.className = "skill-card";
      const skName = getSkillField(sk, "name");
      const skCat = getSkillField(sk, "category");
      const skLbl = getSkillField(sk, "levelLabel");

      el.innerHTML = `
        <div class="skill-top-row">
          <input type="checkbox" class="sk-enable" ${sk.enabled !== false ? "checked" : ""} title="Activo">
          <input type="text" class="sk-name" value="${escHtml(skName)}" placeholder="Habilidad">
          <button type="button" class="icon-btn sk-up" ${idx === 0 ? "disabled" : ""} title="Subir">↑</button>
          <button type="button" class="icon-btn sk-dn" ${idx === skills.length - 1 ? "disabled" : ""} title="Bajar">↓</button>
          <button type="button" class="icon-btn danger sk-del" title="Eliminar">✕</button>
        </div>
        <div class="skill-mid-row">
          <input type="text" class="sk-cat" list="skill-categories-list" value="${escHtml(skCat)}" placeholder="Categoría ATS">
          <select class="sk-group">
            <option value="technical" ${sk.group === "technical" ? "selected" : ""}>Técnica</option>
            <option value="soft" ${sk.group === "soft" ? "selected" : ""}>Competencia</option>
            <option value="language" ${sk.group === "language" ? "selected" : ""}>Idioma</option>
          </select>
          <input type="text" class="sk-lbl" value="${escHtml(skLbl)}" placeholder="Nivel (Avanzado)">
        </div>
        <div class="skill-bot-row">
          <input type="range" class="sk-lvl" min="20" max="100" step="5" value="${sk.level || 80}" style="flex:1;">
          <span class="muted-small sk-pct" style="width:34px;">${sk.level || 80}%</span>
          <label class="switch-inline"><input type="checkbox" class="sk-vis" ${sk.showInVisual !== false ? "checked" : ""}><span>Visual</span></label>
          <label class="switch-inline"><input type="checkbox" class="sk-ats" ${sk.showInAts !== false ? "checked" : ""}><span>ATS</span></label>
        </div>`;

      el.querySelector(".sk-enable").onchange = (e) => {
        const checked = e.target.checked;
        commitChange(() => {
          const liveSk = findSkillById(skId);
          if (liveSk) liveSk.enabled = checked;
        });
      };
      el.querySelector(".sk-name").oninput = (e) => {
        const val = e.target.value;
        commitChange(() => {
          const liveSk = findSkillById(skId);
          if (!liveSk) return;
          setSkillField(liveSk, "name", val);
          if (getActiveLang() === "es") liveSk.atsName = val;
        }, { debouncePreview: true, undoGroup: `skill:${skId}:name` });
      };
      el.querySelector(".sk-cat").oninput = (e) => {
        const val = e.target.value;
        commitChange(() => {
          const liveSk = findSkillById(skId);
          if (liveSk) setSkillField(liveSk, "category", val);
        }, { debouncePreview: true, undoGroup: `skill:${skId}:cat` });
      };
      el.querySelector(".sk-group").onchange = (e) => {
        const val = e.target.value;
        commitChange(() => {
          const liveSk = findSkillById(skId);
          if (liveSk) liveSk.group = val;
        });
      };
      el.querySelector(".sk-lbl").oninput = (e) => {
        const val = e.target.value;
        commitChange(() => {
          const liveSk = findSkillById(skId);
          if (liveSk) setSkillField(liveSk, "levelLabel", val);
        }, { debouncePreview: true, undoGroup: `skill:${skId}:lbl` });
      };
      el.querySelector(".sk-lvl").oninput = (e) => {
        const v = Number(e.target.value);
        el.querySelector(".sk-pct").textContent = `${v}%`;
        commitChange(() => {
          const liveSk = findSkillById(skId);
          if (liveSk) liveSk.level = v;
        }, { debouncePreview: true, undoGroup: `skill:${skId}:lvl` });
      };
      el.querySelector(".sk-vis").onchange = (e) => {
        const checked = e.target.checked;
        commitChange(() => {
          const liveSk = findSkillById(skId);
          if (liveSk) liveSk.showInVisual = checked;
        });
      };
      el.querySelector(".sk-ats").onchange = (e) => {
        const checked = e.target.checked;
        commitChange(() => {
          const liveSk = findSkillById(skId);
          if (liveSk) liveSk.showInAts = checked;
        });
      };
      el.querySelector(".sk-up").onclick = () => {
        commitChange(() => {
          const arr = getEditableSkills();
          const cur = arr.findIndex((s) => s.id === skId);
          if (cur > 0) [arr[cur - 1], arr[cur]] = [arr[cur], arr[cur - 1]];
        }, { reRenderEditors: true });
      };
      el.querySelector(".sk-dn").onclick = () => {
        commitChange(() => {
          const arr = getEditableSkills();
          const cur = arr.findIndex((s) => s.id === skId);
          if (cur >= 0 && cur < arr.length - 1) [arr[cur + 1], arr[cur]] = [arr[cur], arr[cur + 1]];
        }, { reRenderEditors: true });
      };
      el.querySelector(".sk-del").onclick = () => {
        commitChange(() => {
          const arr = getEditableSkills();
          const cur = arr.findIndex((s) => s.id === skId);
          if (cur >= 0) arr.splice(cur, 1);
        }, { reRenderEditors: true, backupLabel: "delete_skill" });
      };

      container.appendChild(el);
    });
    renderAtsSkillsBox();
  }

  function renderAtsSkillsBox() {
    if (!state.master) return;
    const resolved = resolveClientCv();
    const atsSkills = (resolved.skills || []).filter((s) => s.enabled !== false && s.showInAts !== false);
    const groups = window.CVRenderer.groupSkillsByCategory(atsSkills);
    $("#ats-skills-preview").innerHTML = groups.length
      ? groups.map((g) => `<div>• <strong>${escHtml(g.category)}:</strong> ${g.items.map((x) => escHtml(x.atsName || x.name)).join(", ")}.</div>`).join("")
      : "<span class='muted-small'>Sin habilidades marcadas para ATS.</span>";
  }

  function renderAutoLayoutTab() {
    const l = getEditableLayout();
    $("#sel-layout-mode").value = l.mode || "auto";
    $("#sel-layout-pageTarget").value = l.pageTarget || "auto";
    $("#sel-layout-page2Style").value = l.page2Style || "auto";
    $("#sel-layout-skillStyle").value = l.skillStyle || "auto";
    $("#sel-layout-density").value = l.density || "auto";
    $("#sel-layout-eduCols").value = String(l.educationColumns || "auto");
    $("#sel-layout-paper").value = l.paperSize || "letter";
    $("#chk-layout-migration").checked = l.allowZoneMigration !== false;
    $("#chk-layout-openAfter").checked = l.openAfterExport !== false;
    renderLayoutDiagnostics();
  }

  function renderLayoutDiagnostics() {
    const el = $("#layout-diagnostics");
    if (!el) return;
    const r = state.lastReport;
    if (!r) {
      el.innerHTML = '<span class="muted-small">Aún sin diagnóstico: edita el CV para recalcular la vista previa.</span>';
      return;
    }
    const geoNames = {
      sidebar: "Barra lateral",
      banner: "Banner industrial superior",
      top_split: "Cabecera + 2 columnas",
      "ats-linear": "ATS lineal",
    };
    const rows = [
      ["Páginas generadas", `${r.pages}`],
      ["Geometría", geoNames[r.geometry] || r.geometry],
      ["Densidad tipográfica", r.density],
      ["Estilo de habilidades", r.skillStyle],
      [
        "Ocupación por página",
        (r.occupancyByPage || []).map((pct, i) => `P${i + 1}: ${pct}%`).join(" · ") || "—",
      ],
    ];
    if (r.sidebarOccupancyPct !== null && r.sidebarOccupancyPct !== undefined) {
      rows.push(["Ocupación barra lateral", `${r.sidebarOccupancyPct}%`]);
    }
    el.innerHTML = rows
      .map(
        ([label, val]) =>
          `<div class="diag-row"><span>${escHtml(label)}</span><strong>${escHtml(String(val))}</strong></div>`
      )
      .join("");
  }

  /* ========================================================================
     APARIENCIA: GALERÍA DE PALETAS, TIPOGRAFÍAS Y RESUMEN DE DISEÑO
     ======================================================================== */
  function truncateText(str, max) {
    const s = String(str || "");
    return s.length > max ? s.slice(0, max - 1) + "…" : s;
  }

  /* ========================================================================
     PLANTILLAS DE DISEÑO DEL CV CON FOTO (layout, no color)
     ======================================================================== */
  function templateMiniHtml(tpl, swatch) {
    const s = swatch || {};
    const line = (width, color, thin) =>
      `<span class="tpl-line${thin ? " thin" : ""}" style="width:${width};background:${color}"></span>`;
    const photo = (color, round) =>
      `<span class="tpl-photo${round ? " round" : ""}" style="background:${color}"></span>`;
    const body = () =>
      `<span class="tpl-body">${line("72%", s.border)}${line("92%", s.border, true)}${line("84%", s.border, true)}${line("44%", s.accentDark)}</span>`;
    const headLines = (dark) =>
      `<span class="tpl-head-lines">${line("78%", dark ? s.sideFg : s.brand)}${line("58%", dark ? s.accent : s.accentDark, true)}${line("86%", dark ? s.sideSoft : s.border, true)}</span>`;
    switch (tpl.id) {
      case "auto":
        return `<span class="template-mini tpl-split"><span class="tpl-side" style="background:${s.brand}">${line("80%", s.sideSoft)}${line("62%", s.sideSoft, true)}${line("70%", s.sideSoft, true)}</span>${body()}</span>`;
      case "sidebar_left":
        return `<span class="template-mini tpl-split"><span class="tpl-side" style="background:${s.brand}"><span style="display:flex;justify-content:center;margin-bottom:2px">${photo(s.accent)}</span>${line("82%", s.sideSoft)}${line("64%", s.sideSoft, true)}</span>${body()}</span>`;
      case "sidebar_right":
        return `<span class="template-mini tpl-split tpl-split-right"><span class="tpl-side" style="background:${s.brand}"><span style="display:flex;justify-content:center;margin-bottom:2px">${photo(s.accent)}</span>${line("82%", s.sideSoft)}${line("64%", s.sideSoft, true)}</span>${body()}</span>`;
      case "sidebar_light":
        return `<span class="template-mini tpl-split"><span class="tpl-side tpl-side-light" style="background:${s.bgLight};border-right-color:${s.accentDark}"><span style="display:flex;justify-content:center;margin-bottom:2px">${photo(s.accentDark)}</span>${line("82%", s.brand)}${line("64%", s.accentDark, true)}</span>${body()}</span>`;
      case "banner":
        return `<span class="template-mini"><span class="tpl-banner-head" style="background:${s.brand}">${photo(s.accent)}${headLines(true)}</span>${body()}</span>`;
      case "banner_center":
        return `<span class="template-mini"><span class="tpl-banner-head tpl-center" style="background:${s.brand}">${photo(s.accent, true)}${headLines(true)}</span>${body()}</span>`;
      case "band":
        return `<span class="template-mini"><span class="tpl-banner-head tpl-band-head" style="background:${s.brand};border-bottom:4px solid ${s.accent}"><span class="tpl-band-accent" style="background:${s.accent}"></span>${photo(s.accent)}${headLines(true)}</span>${body()}</span>`;
      case "header_photo_right":
        return `<span class="template-mini"><span class="tpl-banner-head tpl-light-head" style="background:${s.bgLight};border-color:${s.accentDark}">${headLines(false)}${photo(s.accentDark)}</span>${body()}</span>`;
      case "split_executive":
        return `<span class="template-mini"><span class="tpl-banner-head" style="background:${s.brand};padding:5px 7px">${photo(s.accent)}${headLines(true)}</span><span class="tpl-top-split"><span class="tpl-col-main">${line("84%", s.border)}${line("90%", s.border, true)}${line("76%", s.border, true)}</span><span class="tpl-col-aside" style="background:${s.bgLight};border-left-color:${s.border}">${line("80%", s.accentDark)}${line("70%", s.border, true)}</span></span></span>`;
      case "timeline_modern":
        return `<span class="template-mini tpl-timeline-mini" style="border-top-color:${s.brand}"><span class="tpl-banner-head" style="padding:5px 8px;border-bottom:1px solid ${s.border}">${photo(s.accentDark, true)}${headLines(false)}</span><span class="tpl-body" style="border-left:2px solid ${s.accentDark};margin:4px 8px;padding:1px 0 1px 6px">${line("75%", s.brand)}${line("90%", s.border, true)}${line("65%", s.border, true)}</span></span>`;
      case "modular_cards":
        return `<span class="template-mini"><span class="tpl-bp-head" style="border-color:${s.brand}">${photo(s.accentDark)}${headLines(false)}<span class="tpl-bp-box" style="border-color:${s.brand}"></span></span><span class="tpl-bp-cards">${line("62%", s.brand)}${line("88%", s.border, true)}</span></span>`;
      case "compact_two_col":
        return `<span class="template-mini"><span class="tpl-banner-head" style="background:${s.brand};padding:4px 7px">${photo(s.accent)}${headLines(true)}</span><span class="tpl-top-split"><span class="tpl-col-main">${line("86%", s.border)}${line("82%", s.border, true)}</span><span class="tpl-col-aside" style="background:#fff;border-left-color:${s.border}">${line("82%", s.accentDark)}${line("75%", s.border, true)}</span></span></span>`;
      case "swiss_minimal":
        return `<span class="template-mini"><span class="tpl-swiss-head" style="border-top-color:${s.brand}">${headLines(false)}${photo(s.accentDark)}</span><span class="tpl-top-split"><span class="tpl-col-aside" style="background:#fff;border-left:none;border-right:1px solid ${s.border};flex:0.85">${line("78%", s.accentDark)}${line("70%", s.border, true)}</span><span class="tpl-col-main">${line("86%", s.brand)}${line("90%", s.border, true)}${line("72%", s.border, true)}</span></span></span>`;
      case "executive_ribbon":
        return `<span class="template-mini"><span class="tpl-ribbon-head" style="border-left-color:${s.brand}">${photo(s.accentDark)}${headLines(false)}</span>${body()}</span>`;
      default:
        return `<span class="template-mini"></span>`;
    }
  }

  function atsTemplateMiniHtml(tpl) {
    const line = (width, color, thin) =>
      `<span class="tpl-line${thin ? " thin" : ""}" style="width:${width};background:${color}"></span>`;
    if (tpl.id === "ats_two_col_sidebar" || tpl.id === "ats_two_col_balanced") {
      const isLeftSide = tpl.id === "ats_two_col_sidebar";
      const side = `<span class="tpl-ats-col-side${isLeftSide ? "" : " right"}">${line("78%", "#0f172a")}${line("90%", "#94a3b8", true)}${line("74%", "#94a3b8", true)}${line("66%", "#0f172a")}${line("84%", "#94a3b8", true)}</span>`;
      const main = `<span class="tpl-ats-col-main">${line("62%", "#0f172a")}${line("94%", "#94a3b8", true)}${line("86%", "#94a3b8", true)}${line("58%", "#0f172a")}${line("90%", "#94a3b8", true)}</span>`;
      return `<span class="template-mini tpl-ats-mini">
        <span class="tpl-ats-head">${line("66%", "#0f172a")}${line("84%", "#64748b", true)}</span>
        <span class="tpl-ats-split">${isLeftSide ? side + main : main + side}</span>
      </span>`;
    }
    if (tpl.id === "ats_swiss_dates") {
      return `<span class="template-mini tpl-ats-mini">
        <span class="tpl-ats-head">${line("64%", "#0f172a")}${line("80%", "#64748b", true)}</span>
        <span class="tpl-ats-sec-bar"></span>
        <span class="tpl-ats-swiss-row">${line("22%", "#64748b", true)}${line("68%", "#94a3b8", true)}</span>
        <span class="tpl-ats-swiss-row">${line("22%", "#64748b", true)}${line("64%", "#94a3b8", true)}</span>
        <span class="tpl-ats-sec-bar"></span>
        <span class="tpl-ats-swiss-row">${line("22%", "#64748b", true)}${line("62%", "#94a3b8", true)}</span>
      </span>`;
    }
    if (tpl.id === "ats_tech_inline") {
      return `<span class="template-mini tpl-ats-mini">
        <span class="tpl-ats-tech-head">
          <span style="width:58%;display:flex;flex-direction:column;gap:2px">${line("92%", "#0f172a")}${line("72%", "#64748b", true)}</span>
          <span style="width:30%;display:flex;flex-direction:column;gap:2px;align-items:flex-end">${line("90%", "#64748b", true)}${line("78%", "#64748b", true)}</span>
        </span>
        <span class="tpl-ats-sec-bar modern"></span>
        ${line("94%", "#94a3b8", true)}
        ${line("86%", "#94a3b8", true)}
      </span>`;
    }
    const isCenter = tpl.id === "ats_harvard" || tpl.id === "ats_latex_icons";
    const isModern = tpl.id === "ats_modern";
    const isExec = tpl.id === "ats_executive";
    const isCompact = tpl.id === "ats_compact";
    const headCls = isCenter ? " center" : isModern ? " modern" : isExec ? " exec" : "";
    const secBar = isModern
      ? `<span class="tpl-ats-sec-bar modern"></span>`
      : isExec
      ? `<span class="tpl-ats-sec-bar exec"></span>`
      : `<span class="tpl-ats-sec-bar"></span>`;
    return `<span class="template-mini tpl-ats-mini">
      <span class="tpl-ats-head${headCls}">
        ${line(isCenter ? "62%" : "72%", "#0f172a")}
        ${line(isCenter ? "76%" : "86%", "#64748b", true)}
      </span>
      ${secBar}
      ${line("92%", "#94a3b8", true)}
      ${line("84%", "#94a3b8", true)}
      ${secBar}
      ${line("88%", "#94a3b8", true)}
      ${isCompact ? line("78%", "#94a3b8", true) : ""}
    </span>`;
  }

  function renderTemplateGallery() {
    const gallery = $("#template-gallery");
    if (!gallery || !window.CVRenderer || !state.master) return;
    const CVR = window.CVRenderer;
    const layout = getEditableLayout();
    const active = CVR.safeTemplate(layout.template);
    const swatch = CVR.paletteSwatch(layout.palette);
    gallery.innerHTML = CVR.TEMPLATES.map(
      (tpl) => `
      <button type="button" class="palette-card ${tpl.id === active ? "active" : ""}" data-template="${tpl.id}" title="Aplicar la plantilla ${escHtml(tpl.name)} al CV Visual">
        ${templateMiniHtml(tpl, swatch)}
        <span class="palette-meta">
          <span class="palette-name">${escHtml(tpl.name)}</span>
          <span class="palette-blurb">${escHtml(tpl.blurb)}</span>
          <span class="palette-tag">${escHtml(tpl.tag)}</span>
        </span>
      </button>`
    ).join("");
    gallery.querySelectorAll("[data-template]").forEach((btn) => {
      btn.onclick = () => {
        const id = btn.dataset.template;
        if (state.previewMode === "ats") setPreviewMode("visual");
        if (CVR.safeTemplate(getEditableLayout().template) === id) {
          refreshLivePreview();
          return;
        }
        commitChange(
          () => {
            setEditableLayoutField("template", id);
          },
          { reRenderEditors: true }
        );
      };
    });
    const badge = $("#template-count-badge");
    if (badge) badge.textContent = `${CVR.TEMPLATES.length} plantillas`;
  }

  function renderAtsTemplateGallery() {
    const gallery = $("#ats-template-gallery");
    if (!gallery || !window.CVRenderer || !state.master) return;
    const CVR = window.CVRenderer;
    const active = CVR.safeAtsTemplate(getEditableLayout().atsTemplate);
    gallery.innerHTML = CVR.ATS_TEMPLATES.map(
      (tpl) => `
      <button type="button" class="palette-card ${tpl.id === active ? "active" : ""}" data-ats-template="${tpl.id}" title="Aplicar el diseño ${escHtml(tpl.name)} al CV ATS">
        ${atsTemplateMiniHtml(tpl)}
        <span class="palette-meta">
          <span class="palette-name">${escHtml(tpl.name)}</span>
          <span class="palette-blurb">${escHtml(tpl.blurb)}</span>
          <span class="palette-tag">${escHtml(tpl.tag)}</span>
        </span>
      </button>`
    ).join("");
    gallery.querySelectorAll("[data-ats-template]").forEach((btn) => {
      btn.onclick = () => {
        const id = btn.dataset.atsTemplate;
        if (state.previewMode === "visual") setPreviewMode("ats");
        if (CVR.safeAtsTemplate(getEditableLayout().atsTemplate) === id) {
          refreshLivePreview();
          return;
        }
        commitChange(
          () => {
            setEditableLayoutField("atsTemplate", id);
          },
          { reRenderEditors: true }
        );
      };
    });
    const badge = $("#ats-template-count-badge");
    if (badge) badge.textContent = `${CVR.ATS_TEMPLATES.length} diseños ATS`;
  }

  function renderPaletteGallery() {
    const gallery = $("#palette-gallery");
    if (!gallery || !window.CVRenderer || !state.master) return;
    const CVR = window.CVRenderer;
    const active = CVR.safePalette(getEditableLayout().palette);
    gallery.innerHTML = CVR.PALETTES.map((p) => {
      const s = CVR.paletteSwatch(p.id);
      return `
        <button type="button" class="palette-card ${p.id === active ? "active" : ""}" data-palette="${p.id}" title="Aplicar la plantilla ${escHtml(p.name)} al CV Visual">
          <span class="palette-mini" style="background:${s.bgLight}">
            <span class="palette-mini-side" style="background:${s.brand}">
              <span class="pm-photo" style="background:${s.accent}"></span>
              <span class="pm-line" style="background:${s.sideSoft};width:82%"></span>
              <span class="pm-line thin" style="background:${s.sideSoft};width:62%"></span>
              <span class="pm-line thin" style="background:${s.sideSoft};width:74%"></span>
            </span>
            <span class="palette-mini-body">
              <span class="pm-title" style="background:${s.brand};width:72%"></span>
              <span class="pm-line" style="background:${s.accentDark};width:46%"></span>
              <span class="pm-line thin" style="background:${s.border};width:92%"></span>
              <span class="pm-line thin" style="background:${s.border};width:78%"></span>
            </span>
          </span>
          <span class="palette-meta">
            <span class="palette-name">${escHtml(p.name)}</span>
            <span class="palette-blurb">${escHtml(p.blurb)}</span>
            <span class="palette-tag">${escHtml(p.tag)}</span>
          </span>
          <span class="palette-swatches">
            ${[s.brand, s.accent, s.accentDark, s.bgLight]
              .map((c) => `<span class="swatch" style="background:${c}"></span>`)
              .join("")}
          </span>
        </button>`;
    }).join("");

    gallery.querySelectorAll(".palette-card").forEach((btn) => {
      btn.onclick = () => {
        const id = btn.dataset.palette;
        if (state.previewMode === "ats") setPreviewMode("visual");
        if (CVR.safePalette(getEditableLayout().palette) === id) {
          refreshLivePreview();
          return;
        }
        commitChange(() => {
          setEditableLayoutField("palette", id);
        }, { reRenderEditors: true });
      };
    });

    const badge = $("#palette-count-badge");
    if (badge) badge.textContent = `${CVR.PALETTES.length} paletas`;
  }

  function fontSelectLabel(font, available) {
    return `#${font.rank} · ${font.name}${available ? "" : " (respaldo)"}`;
  }

  function applyFontChoice(font, fieldKey = "fontFamily") {
    if (!font) return;
    const layout = getEditableLayout();
    const current = window.CVRenderer.safeFont(
      fieldKey === "atsFontFamily" ? layout.atsFontFamily || layout.fontFamily : layout.fontFamily
    );
    if (current === font.id) return;
    commitChange(
      () => {
        setEditableLayoutField(fieldKey, font.id);
      },
      { reRenderEditors: true }
    );
  }

  function renderSingleFontControl(cfg) {
    const CVR = window.CVRenderer;
    const layout = getEditableLayout();
    const rawVal = cfg.fieldKey === "atsFontFamily" ? layout.atsFontFamily || layout.fontFamily : layout.fontFamily;
    const active = CVR.safeFont(rawVal);
    const picker = $(cfg.pickerSel);
    if (picker) {
      picker.innerHTML = "";
      CVR.FONTS.forEach((f) => {
        const available = CVR.fontAvailable(f.id);
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `font-item ${f.id === active ? "active" : ""}${available ? "" : " unavailable"}`;
        btn.dataset.font = f.id;
        if (!available) {
          btn.title = `${f.name} no se detectó instalada: si la eliges, el navegador aplicará su fuente de respaldo.`;
        }
        const stack = CVR.fontStack(f.id);
        if (stack) btn.style.fontFamily = stack;
        btn.innerHTML = `
          <span class="font-sample">Aa</span>
          <span class="font-info">
            <span class="font-name">${escHtml(f.name)}</span>
            <span class="font-note">${escHtml(f.note)}</span>
          </span>
          <span class="font-side">
            <span class="font-rank-badge">#${f.rank}</span>
            <span class="font-group-badge">${escHtml(f.group)}</span>
            ${available ? "" : `<span class="font-avail-badge">Respaldo</span>`}
          </span>`;
        btn.onclick = () => applyFontChoice(f, cfg.fieldKey);
        picker.appendChild(btn);
      });
    }

    const badge = $(cfg.badgeSel);
    if (badge) badge.textContent = `${CVR.FONTS.length} recomendadas`;

    const optionsHtml = CVR.FONTS.map((f) => {
      const available = CVR.fontAvailable(f.id);
      return `<option value="${escHtml(f.id)}" ${f.id === active ? "selected" : ""}>${escHtml(
        fontSelectLabel(f, available)
      )}</option>`;
    }).join("");

    cfg.selectSels.forEach((selector) => {
      const sel = $(selector);
      if (!sel) return;
      sel.innerHTML = optionsHtml;
      sel.onchange = (event) => {
        const font = CVR.FONTS.find((item) => item.id === event.target.value);
        applyFontChoice(font, cfg.fieldKey);
      };
    });

    const activeFont = CVR.FONTS.find((f) => f.id === active) || CVR.FONTS[0];
    const topLabel = $(cfg.topLabelSel);
    if (topLabel && activeFont) {
      topLabel.textContent = `#${activeFont.rank} · ${activeFont.name}`;
      topLabel.style.fontFamily = CVR.fontStack(activeFont.id);
    }
    const topMenu = $(cfg.topMenuSel);
    if (topMenu) {
      topMenu.innerHTML = "";
      CVR.FONTS.forEach((f) => {
        const opt = document.createElement("button");
        opt.type = "button";
        opt.className = `font-top-opt ${f.id === active ? "active" : ""}`;
        opt.setAttribute("role", "option");
        opt.setAttribute("aria-selected", f.id === active ? "true" : "false");
        const stack = CVR.fontStack(f.id);
        opt.style.fontFamily = stack;
        opt.innerHTML = `
          <span class="font-top-opt-name">#${f.rank} · ${escHtml(f.name)}</span>
          <span class="font-top-opt-sample">Diseño &amp; Gestión</span>`;
        opt.onclick = () => {
          applyFontChoice(f, cfg.fieldKey);
          topMenu.classList.add("hidden");
          const trig = $(cfg.topBtnSel);
          if (trig) trig.setAttribute("aria-expanded", "false");
        };
        topMenu.appendChild(opt);
      });
    }
  }

  function renderFontPicker() {
    if (!window.CVRenderer || !state.master) return;
    renderSingleFontControl({
      fieldKey: "fontFamily",
      pickerSel: "#font-picker",
      badgeSel: "#font-count-badge",
      selectSels: ["#sel-font-family", "#sel-font-top"],
      topLabelSel: "#font-top-label",
      topMenuSel: "#font-top-menu",
      topBtnSel: "#btn-font-top",
    });
    renderSingleFontControl({
      fieldKey: "atsFontFamily",
      pickerSel: "#ats-font-picker",
      badgeSel: "#ats-font-count-badge",
      selectSels: ["#sel-ats-font-family", "#sel-ats-font-top"],
      topLabelSel: "#ats-font-top-label",
      topMenuSel: "#ats-font-top-menu",
      topBtnSel: "#btn-ats-font-top",
    });
  }

  function renderDesignSummary() {
    const el = $("#design-summary");
    if (!el || !state.master || !window.CVRenderer) return;
    const CVR = window.CVRenderer;
    const l = getEditableLayout();
    const pal = CVR.PALETTES.find((p) => p.id === CVR.safePalette(l.palette));
    const font = CVR.FONTS.find((f) => f.id === CVR.safeFont(l.fontFamily));
    const atsFont = CVR.FONTS.find((f) => f.id === CVR.safeFont(l.atsFontFamily || l.fontFamily));
    const theme = themePref();
    const tpl = CVR.TEMPLATES.find((t) => t.id === CVR.safeTemplate(l.template));
    const atsTpl = CVR.ATS_TEMPLATES.find((t) => t.id === CVR.safeAtsTemplate(l.atsTemplate));
    const formatFontLabel = (f) =>
      f ? `#${f.rank} · ${f.name}` + (CVR.fontAvailable(f.id) ? "" : " (no instalada)") : "—";
    const rows = [
      ["Plantilla de diseño (CV con foto)", tpl ? tpl.name : "—"],
      ["Plantilla de diseño (CV ATS)", atsTpl ? atsTpl.name : "—"],
      ["Paleta del CV Visual", pal ? pal.name : "—"],
      ["Fuente (CV Visual)", formatFontLabel(font)],
      ["Fuente (CV ATS)", formatFontLabel(atsFont)],
      ["Tamaño de papel", l.paperSize === "a4" ? "A4 (210×297 mm)" : 'Carta (8.5×11")'],
      ["Tema de la interfaz", theme === "light" ? "Claro" : theme === "auto" ? "Automático (sistema)" : "Oscuro"],
      [
        "Visual / ATS / Paletas / Fuentes",
        `${CVR.TEMPLATES.length} / ${CVR.ATS_TEMPLATES.length} / ${CVR.PALETTES.length} / ${CVR.FONTS.length}`,
      ],
    ];
    el.innerHTML = rows
      .map(
        ([k, v]) =>
          `<div class="design-summary-row"><span>${escHtml(k)}</span><strong>${escHtml(v)}</strong></div>`
      )
      .join("");
  }

  function renderProportionOptions() {
    if (!state.master) return;
    const l = getEditableLayout();
    const fs = l.fontScale || "recommended";
    const sm = ["recommended", "wide", "extra_wide"].includes(l.sideMargin) ? l.sideMargin : "recommended";
    $$("[data-font-scale]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.fontScale === fs);
    });
    $$("[data-side-margin]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.sideMargin === sm);
    });
    $$("[data-nav-margin]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.navMargin === sm);
    });
  }

  /* ========================================================================
     ASISTENTE DE IA LOCAL: DETECCIÓN, TRADUCCIÓN Y SUGERENCIAS
     ======================================================================== */
  function providerById(id) {
    const providers = (state.aiStatus && state.aiStatus.providers) || [];
    return providers.find((p) => p.id === id) || null;
  }

  function aiModelLabel(sel) {
    const s = sel || currentAiSelection();
    const prov = providerById(s.providerId);
    return s.model || (prov && prov.models && prov.models[0] && prov.models[0].id) || "";
  }

  function updateAiPill() {
    const dot = $("#ai-dot");
    const pill = $("#ai-pill");
    const usageBadge = $("#ai-usage-badge");
    if (!dot || !pill || !state.master) return;
    const sel = currentAiSelection();
    const usage = (state.aiStatus && state.aiStatus.usageStats) || null;
    if (usageBadge) {
      if (usage && usage.quotaExhausted) {
        usageBadge.textContent = "0 rest.";
        usageBadge.title = "SenseNova reportó límite temporal/diario (HTTP 429). Se reinicia al final del día.";
      } else if (usage) {
        const limit = Number(usage.dailyLimit || 1000);
        const used = Number(usage.requests || 0);
        const remaining = usage.remaining != null ? Number(usage.remaining) : Math.max(0, limit - used);
        usageBadge.textContent = `${remaining} rest.`;
        usageBadge.title = `SenseNova · Restantes hoy: ${remaining} de ${limit} (usados: ${used}, ${usage.tokens || 0} tokens). Se reinicia al final del día.`;
      } else {
        usageBadge.textContent = "SenseNova";
      }
    }
    if (!state.aiStatus) {
      dot.className = "ai-dot";
      pill.title = "Conectando con Multi-IA…";
      return;
    }
    const prov = providerById(sel.providerId);
    const model = aiModelLabel(sel);
    const provName = (prov && prov.label) || sel.providerId || "IA";
    if (prov && prov.available && model) {
      dot.className = "ai-dot ok";
      pill.title = `${provName} conectado: ${model} (${prov.models.length} opción(es)). Pulsa ↻ para actualizar.`;
    } else if (prov && prov.available) {
      dot.className = "ai-dot warn";
      pill.title = "Proveedor conectado, elige un modelo.";
    } else {
      dot.className = "ai-dot err";
      pill.title = (prov && prov.error) || "Sin conexión con el proveedor de IA. Pulsa ↻ para reintentar.";
    }
  }

  function renderAiPanel() {
    const provSel = $("#sel-ai-provider");
    if (!state.master) return;
    const ai = aiSettings();
    const status = state.aiStatus;
    const fallback = {
      id: "sensenova",
      label: "SenseNova API",
      baseUrl: "https://token.sensenova.ai/v1",
      available: false,
      models: ai.model ? [{ id: ai.model, label: ai.model }] : [],
      error: "Sin detectar todavía",
    };
    const providers = (status && status.providers && status.providers.length) ? status.providers : [fallback];
    const currentId = ai.providerId || providers[0].id;
    if (provSel) {
      provSel.innerHTML = providers
        .map((p) => {
          const suffix = p.available ? "" : " · sin conexión";
          return `<option value="${escHtml(p.id)}" ${p.id === currentId ? "selected" : ""}>${escHtml(p.label + suffix)}</option>`;
        })
        .join("");
    }
    const prov = providers.find((p) => p.id === currentId) || {
      id: currentId,
      label: currentId === "auto" ? "Rotación Inteligente (Multi-IA)" : currentId,
      baseUrl: "",
      available: false,
      models: [],
    };

    renderAiModels(prov, ai.model);

    const ep = $("#inp-ai-endpoint");
    if (ep) {
      if (prov.id === "auto") {
        ep.value = "Automático (según proveedor en rotación)";
        ep.disabled = true;
      } else {
        ep.disabled = false;
        ep.value = (ai.endpoints && ai.endpoints[prov.id]) || prov.baseUrl || "";
      }
    }
    const timeout = $("#inp-ai-timeout");
    if (timeout) timeout.value = Number(ai.timeoutSec) || 120;
    const temp = $("#inp-ai-temp");
    if (temp) temp.value = Number(ai.temperature) || 0.2;

    renderAiStatusBox();
  }

  function renderAiModels(prov, selected) {
    const targets = [$("#sel-ai-model"), $("#sel-ai-model-top")].filter(Boolean);
    if (!targets.length) return;
    if (prov && prov.id === "auto") {
      const autoLabel = (prov.models && prov.models[0] && prov.models[0].label)
        || "Rotación automática por empresa (Multi-IA)";
      targets.forEach((sel) => {
        sel.innerHTML = `<option value="auto-rotate" selected>${escHtml(autoLabel)}</option>`;
        sel.disabled = true;
      });
      aiSettings().model = "auto-rotate";
      return;
    }
    const models = (prov && prov.models) || [];
    if (!models.length) {
      targets.forEach((sel) => {
        sel.innerHTML = '<option value="">(sin modelos)</option>';
        sel.disabled = true;
      });
      return;
    }
    const suggested = state.aiStatus && state.aiStatus.selected && state.aiStatus.selected.providerId === (prov && prov.id)
      ? state.aiStatus.selected.model
      : models[0].id;
    const chosen = models.some((m) => m.id === selected) ? selected : suggested;
    const optionsHtml = models
      .map((m) => `<option value="${escHtml(m.id)}" ${m.id === chosen ? "selected" : ""}>${escHtml(m.label || m.id)}</option>`)
      .join("");
    targets.forEach((sel) => {
      sel.disabled = false;
      sel.innerHTML = optionsHtml;
    });
    if (!selected || !models.some((m) => m.id === selected)) {
      aiSettings().model = chosen;
    }
  }

  function renderAiStatusBox() {
    const box = $("#ai-status-box");
    if (!box) return;
    const status = state.aiStatus;
    if (!status) {
      box.className = "ai-status-box";
      box.textContent = "Conectando con SenseNova API…";
      return;
    }
    const providers = status.providers || [];
    const available = providers.filter((p) => p.available);
    const usage = status.usageStats || {};
    if (available.length) {
      const lastUsed = usage.lastProvider && usage.lastModel
        ? ` · Último uso: ${escHtml(usage.lastProvider)} (${escHtml(usage.lastModel)})`
        : "";
      box.className = "ai-status-box ok";
      box.innerHTML =
        `<strong>Multi-IA lista (${usage.requests || 0} peticiones hoy · ${usage.tokens || 0} tokens${lastUsed}).</strong>` +
        available
          .map(
            (p) =>
              `<div>${escHtml(p.label)} · ${p.models.length} opción(es): <code>${escHtml(p.models.map((m) => m.id).join(", "))}</code></div>`
          )
          .join("") +
        `<div class="muted-small" style="margin-top:4px;">Si un proveedor alcanza límite temporal (HTTP 429), la app rota automáticamente al siguiente disponible.</div>`;
    } else {
      const selProv = providerById(currentAiSelection().providerId) || providers[0];
      box.className = "ai-status-box warn";
      box.innerHTML =
        `<strong>No hay claves de IA activas en este equipo.</strong><br>` +
        `${escHtml((selProv && selProv.error) || status.hint || "Revisa tu conexión a internet o tus claves API.")}` +
        `<div class="muted-small" style="margin-top:6px;">Recomendamos activar gratis <strong>Mistral AI</strong> (<code>console.mistral.ai</code>), <strong>OpenRouter :free</strong> o <strong>Groq</strong> en <em>⋯ Más → 🔐 Mis claves API</em>.</div>` +
        `<div class="btn-row" style="margin-top:6px;"><button type="button" id="btn-ai-status-open-byok" class="secondary-btn">🔐 Configurar mis claves API</button></div>`;
      const btnByokShortcut = $("#btn-ai-status-open-byok");
      if (btnByokShortcut) {
        btnByokShortcut.onclick = () => {
          $("#modal-ai-settings")?.classList.add("hidden");
          openByokKeysModal();
        };
      }
    }
  }

  async function fetchAiStatus(forceRefresh) {
    if (!state.master) return;
    const wheel = $("#btn-ai-refresh-top");
    if (wheel && forceRefresh) wheel.classList.add("spinning");
    try {
      const data = await postJson("/api/ai/status", {
        refresh: !!forceRefresh,
        settings: currentAiSelection(),
      });
      state.aiStatus = data;
      if (forceRefresh) {
        const prov = providerById(currentAiSelection().providerId);
        const count = prov && prov.models ? prov.models.length : 0;
        const pLabel = (prov && prov.label) || "Multi-IA";
        showToast(
          prov && prov.available
            ? `${escHtml(pLabel)} actualizado: <strong>${count} opción(es)</strong> disponibles.`
            : `No se pudo actualizar ${escHtml(pLabel)}: ${escHtml((prov && prov.error) || "sin conexión")}`,
          !(prov && prov.available)
        );
      }
    } catch (err) {
      state.aiStatus = { providers: [], hint: err.message };
    } finally {
      if (wheel) wheel.classList.remove("spinning");
    }
    renderAiPanel();
    updateAiPill();
    refreshTranslationState();
  }

  async function refreshTranslationState() {
    const box = $("#ai-translation-state");
    if (!box || !state.master) return;
    if (!state.aiStatus) {
      box.innerHTML = '<span class="muted-small">Esperando detección de la IA local…</span>';
      return;
    }
    const prov = providerById(currentAiSelection().providerId);
    if (!prov || !prov.available) {
      box.innerHTML =
        '<span class="muted-small">Configura y conecta la IA local para calcular la traducción pendiente.</span>';
      return;
    }
    box.innerHTML = '<span class="muted-small">Calculando modificaciones pendientes…</span>';
    try {
      const data = await postJson("/api/ai/translate/plan", {
        master: state.master,
        mode: "pending",
        ...currentAiSelection(),
      });
      if (!data.pendingKeys) {
        box.innerHTML = `<span class="ok-count">✓ Traducción al día</span><span class="muted-small">${data.totalKeys} campos ya traducidos.</span>`;
      } else {
        box.innerHTML = `<span class="pending-count">${data.pendingKeys} de ${data.totalKeys} campos pendientes</span><span class="muted-small">Se agruparán en ${data.chunks.length} lote(s) para la IA.</span>`;
      }
    } catch (err) {
      box.innerHTML = `<span class="muted-small">No se pudo calcular: ${escHtml(err.message)}</span>`;
    }
  }

  async function testAiConnection() {
    const box = $("#ai-status-box");
    if (box) {
      box.className = "ai-status-box";
      box.textContent = "Probando conexión con la IA local…";
    }
    try {
      const data = await postJson("/api/ai/test", { ...currentAiSelection() });
      if (box) {
        box.className = "ai-status-box ok";
        box.innerHTML = `<strong>Conexión correcta.</strong> ${escHtml(data.detail || "")}`;
      }
      showToast(`IA local OK: ${escHtml(data.detail || "el modelo respondió")}.`);
      fetchAiStatus(true);
    } catch (err) {
      if (box) {
        box.className = "ai-status-box err";
        box.innerHTML = `<strong>Sin conexión:</strong> ${escHtml(err.message)}`;
      }
    }
  }

  /* ------------------------ Traducción con IA ------------------------ */
  function addTranslateLog(msg, kind) {
    const log = $("#translate-log");
    if (!log) return;
    const line = document.createElement("div");
    line.className = `ai-log-line ${kind || ""}`;
    const ico = kind === "ok" ? "✓" : kind === "err" ? "✕" : kind === "warn" ? "⚠" : "•";
    line.innerHTML = `<span class="ai-log-ico">${ico}</span><span>${msg}</span>`;
    log.appendChild(line);
    log.scrollTop = log.scrollHeight;
  }

  function setTranslateProgress(pct) {
    const fill = $("#translate-progress-fill");
    const label = $("#translate-progress-label");
    const p = Math.max(0, Math.min(100, Math.round(pct)));
    if (fill) fill.style.width = `${p}%`;
    if (label) label.textContent = `${p}%`;
  }

  function updateTranslateButtons() {
    const run = $("#btn-translate-run");
    const all = $("#btn-translate-all");
    if (!run || !all) return;
    const ctx = state.translateCtx;
    const busy = state.translating;
    run.disabled = busy || !ctx || !ctx.pendingKeys;
    all.disabled = busy || !ctx;
  }

  function activeTranslateTarget() {
    return getActiveLang() === "pt" ? "pt" : "en";
  }

  function openTranslateModal() {
    const modal = $("#modal-translate");
    if (!modal) return;
    modal.classList.remove("hidden");
    const targetLang = activeTranslateTarget();
    const targetBadge = $("#translate-target-badge");
    if (targetBadge) targetBadge.textContent = targetLang.toUpperCase();
    const viewLbl = $("#translate-view-switch-label");
    if (viewLbl) {
      viewLbl.textContent =
        targetLang === "pt"
          ? "Al terminar, mostrar el CV en portugués para revisarlo"
          : "Al terminar, mostrar el CV en inglés para revisarlo";
    }
    const uncBox = $("#translate-uncertainties");
    if (uncBox) {
      uncBox.innerHTML = "";
      uncBox.classList.add("hidden");
    }
    const log = $("#translate-log");
    if (log) log.innerHTML = "";
    setTranslateProgress(0);
    const summary = $("#translate-plan-summary");
    if (summary) {
      summary.className = "ai-callout";
      summary.textContent = "Analizando modificaciones pendientes…";
    }
    state.translateCtx = null;
    updateTranslateButtons();
    planTranslation("pending");
  }

  async function planTranslation(mode) {
    if (!state.master) return null;
    if (!state.aiStatus) await fetchAiStatus(false);
    const summary = $("#translate-plan-summary");
    const sel = currentAiSelection();
    const targetLang = activeTranslateTarget();
    try {
      const data = await postJson("/api/ai/translate/plan", {
        master: state.master,
        mode: mode || "pending",
        targetLang,
        ...sel,
      });
      data.targetLang = targetLang;
      state.translateCtx = data;
      const prov = providerById(data.providerId || sel.providerId);
      const label = $("#translate-model-label");
      if (label) {
        label.textContent = `IA: ${(prov && prov.label) || sel.providerId} · ${data.model || aiModelLabel(sel) || "modelo por defecto"}`;
      }
      if (summary) {
        if (!data.pendingKeys) {
          summary.innerHTML =
            `<strong>Todo traducido (${targetLang.toUpperCase()}).</strong> No hay modificaciones pendientes desde la última traducción. ` +
            `Usa «Re-traducir todo» si quieres regenerar la capa ${targetLang.toUpperCase()} completa (${data.totalKeys} campos).`;
        } else {
          const baselineNote =
            data.baselineKeys && data.baselineKeys.length
              ? ` ${data.baselineKeys.length} textos ya traducidos se registrarán sin gastar IA.`
              : "";
          summary.innerHTML =
            `<strong>${data.pendingKeys} campos</strong> (${data.uniqueEntries} textos únicos) se traducirán a <strong>${targetLang.toUpperCase()}</strong> en ` +
            `<strong>${data.chunks.length} lote(s)</strong>. Tu texto base en español no se modifica.` +
            baselineNote;
        }
      }
      updateTranslateButtons();
      return data;
    } catch (err) {
      if (summary) {
        summary.className = "ai-callout";
        summary.innerHTML = `<strong>No se pudo preparar la traducción:</strong> ${escHtml(err.message)}`;
      }
      state.translateCtx = null;
      updateTranslateButtons();
      return null;
    }
  }

  function registerTranslationBaseline(plan) {
    const keys = Array.isArray(plan && plan.baselineKeys) ? plan.baselineKeys : [];
    if (!keys.length) return 0;
    const en = ensureEnNode();
    if (!en._meta || typeof en._meta !== "object") en._meta = {};
    if (!en._meta.sources || typeof en._meta.sources !== "object") en._meta.sources = {};
    let registered = 0;
    keys.forEach((key) => {
      if (plan.hashes && plan.hashes[key]) {
        en._meta.sources[key] = plan.hashes[key];
        registered += 1;
      }
    });
    if (registered) {
      en._meta.updatedAt = new Date().toISOString();
      scheduleSave(false);
    }
    return registered;
  }

  async function startTranslation(mode) {
    if (state.translating) return;
    const plan = await planTranslation(mode || "pending");
    if (!plan) return;
    const baseline = registerTranslationBaseline(plan);
    if (baseline) {
      addTranslateLog(
        `Se registraron ${baseline} textos ya traducidos (sin gastar IA) para detectar cambios futuros.`,
        "ok"
      );
    }
    if (!plan.chunks || !plan.chunks.length) {
      if (baseline) {
        state.translateCtx = plan;
        updateTranslateButtons();
        showToast("Traducción al día: se registró la huella de los textos ya traducidos.");
        refreshTranslationState();
      }
      return;
    }
    await runTranslationChunks(plan);
  }

  async function runTranslationChunks(plan) {
    const total = plan.chunks.length;
    const sel = currentAiSelection();
    const targetLang = plan.targetLang || activeTranslateTarget();
    state.translating = true;
    updateTranslateButtons();
    const log = $("#translate-log");
    if (log) log.innerHTML = "";
    const uncBox = $("#translate-uncertainties");
    if (uncBox) {
      uncBox.innerHTML = "";
      uncBox.classList.add("hidden");
    }
    addTranslateLog(`Traduciendo a <strong>${targetLang.toUpperCase()}</strong> con <strong>${escHtml(plan.model || aiModelLabel(sel) || "SenseNova")}</strong>…`);
    const translations = {};
    const allUncertainties = [];
    let okChunks = 0;
    let failedChunks = 0;

    for (let i = 0; i < total; i++) {
      const chunk = plan.chunks[i];
      setTranslateProgress((i / total) * 100);
      addTranslateLog(
        `Lote ${i + 1}/${total} · ${escHtml(chunk.label)} (${chunk.entries.length} textos)…`
      );
      try {
        const res = await postJson("/api/ai/translate/chunk", {
          chunk,
          targetLang,
          providerId: sel.providerId,
          model: sel.model,
          timeoutSec: sel.timeoutSec,
          temperature: sel.temperature,
          endpoints: sel.endpoints,
        });
        Object.assign(translations, res.translations || {});
        if (Array.isArray(res.uncertainties) && res.uncertainties.length) {
          allUncertainties.push(...res.uncertainties);
        }
        okChunks += 1;
        addTranslateLog(
          `Lote ${i + 1} traducido (${Object.keys(res.translations || {}).length} textos).`,
          "ok"
        );
      } catch (err) {
        failedChunks += 1;
        addTranslateLog(`Lote ${i + 1}: ${escHtml(err.message)}`, "err");
      }
    }

    setTranslateProgress(100);
    state.translating = false;
    updateTranslateButtons();

    if (!okChunks) {
      addTranslateLog(
        "No se pudo traducir ningún lote. Revisa la conexión con SenseNova o prueba otro modelo con ↻.",
        "err"
      );
      return;
    }

    const applied = applyTranslationResults(plan, translations);
    addTranslateLog(
      `Aplicado: ${applied} valores en la capa ${targetLang.toUpperCase()}. ${failedChunks ? `${failedChunks} lote(s) fallaron.` : "Sin errores."}`,
      failedChunks ? "warn" : "ok"
    );
    if (uncBox && allUncertainties.length) {
      const seenTerms = new Set();
      const uniqueUnc = allUncertainties.filter((u) => {
        const k = `${u.term}|${u.question}`;
        if (seenTerms.has(k)) return false;
        seenTerms.add(k);
        return true;
      });
      uncBox.classList.remove("hidden");
      uncBox.innerHTML =
        `<strong>❓ Consultas de SenseNova sobre contexto / nombres propios:</strong>` +
        `<ul style="margin:6px 0 0 18px;">` +
        uniqueUnc.map((u) => `<li>${u.term ? `<code>${escHtml(u.term)}</code>: ` : ""}${escHtml(u.question)}</li>`).join("") +
        `</ul>`;
    }
    refreshTranslationState();

    const switchChk = $("#chk-translate-view-en");
    if (switchChk && switchChk.checked && state.master.activeLanguage !== targetLang) {
      state.master.activeLanguage = targetLang;
      renderAllEditors();
      refreshLivePreview();
      scheduleSave(true);
      addTranslateLog(`Vista previa cambiada a ${targetLang.toUpperCase()} para revisar el resultado.`, "ok");
    }
  }

  function applyTranslationKey(en, key, value) {
    const parts = String(key).split(":");
    const scope = parts[0];
    const clean = (v) => (typeof v === "string" ? v.trim() : v);
    if (scope === "personal") {
      if (!parts[1]) return false;
      en.personal[parts[1]] = clean(value);
      return true;
    }
    if (scope === "qr") {
      en.qrLabel = clean(value);
      return true;
    }
    if (scope === "section") {
      const secId = parts[1];
      const field = parts[2];
      if (!secId || !field) return false;
      if (!en.sections[secId]) en.sections[secId] = { items: {} };
      if (!en.sections[secId].items) en.sections[secId].items = {};
      en.sections[secId][field] = clean(value);
      return true;
    }
    if (scope === "item") {
      const secId = parts[1];
      const itemId = parts[2];
      const field = parts[3];
      if (!secId || !itemId || !field) return false;
      if (!en.sections[secId]) en.sections[secId] = { items: {} };
      if (!en.sections[secId].items) en.sections[secId].items = {};
      if (!en.sections[secId].items[itemId]) en.sections[secId].items[itemId] = {};
      const item = en.sections[secId].items[itemId];
      if (field === "bullets") {
        if (Array.isArray(value)) {
          item.bullets = value.map((b) => String(b).trim()).filter(Boolean);
        } else {
          item.bullets = String(value || "")
            .split("\n")
            .map((b) => b.replace(/^[-•*·▪]\s*/, "").trim())
            .filter(Boolean);
        }
      } else {
        item[field] = clean(value);
      }
      return true;
    }
    if (scope === "skill") {
      const skId = parts[1];
      const field = parts[2];
      if (!skId || !field) return false;
      if (!en.skills[skId]) en.skills[skId] = {};
      en.skills[skId][field] = clean(value);
      return true;
    }
    if (scope === "preset") {
      const pid = parts[1];
      const field = parts[2];
      if (!pid || !field) return false;
      if (!en.presets[pid]) en.presets[pid] = {};
      en.presets[pid][field] = clean(value);
      return true;
    }
    return false;
  }

  function applyTranslationResults(plan, translations) {
    const targetLang = (plan && plan.targetLang) || activeTranslateTarget();
    const en = ensureLangNode(targetLang);
    if (!en._meta || typeof en._meta !== "object") en._meta = {};
    if (!en._meta.sources || typeof en._meta.sources !== "object") en._meta.sources = {};
    let applied = 0;
    (plan.chunks || []).forEach((chunk) => {
      (chunk.entries || []).forEach((entry) => {
        if (!(entry.id in translations)) return;
        const value = translations[entry.id];
        if (value === undefined || value === null) return;
        (entry.keys || []).forEach((key) => {
          if (applyTranslationKey(en, key, value)) applied += 1;
          if (plan.hashes && plan.hashes[key]) en._meta.sources[key] = plan.hashes[key];
        });
      });
    });
    en._meta.updatedAt = new Date().toISOString();
    en._meta.providerId = plan.providerId || currentAiSelection().providerId;
    en._meta.model = plan.model || currentAiSelection().model;
    pushUndoSnapshot();
    renderAllEditors();
    refreshLivePreview();
    scheduleSave(true);
    showToast(`Traducción aplicada: <strong>${applied} valores</strong> en la capa ${targetLang.toUpperCase()}.`);
    return applied;
  }

  /* ------------------------ Sugerencias con IA ------------------------ */
  function renderSuggestMeta() {
    const el = $("#suggest-ai-meta");
    if (!el || !state.master) return;
    const sel = currentAiSelection();
    const prov = providerById(sel.providerId);
    const model = aiModelLabel(sel);
    const preset = getActivePreset();
    el.innerHTML = [
      `<span class="t-badge cyan">${escHtml(getActiveLang().toUpperCase())}</span>`,
      `<span class="t-badge">${escHtml(preset ? preset.name : "Base")}</span>`,
      `<span class="t-badge">${escHtml((prov && prov.label) || sel.providerId)}</span>`,
      model ? `<span class="t-badge">🤖 ${escHtml(model)}</span>` : "",
    ].join("");
  }

  function openSuggestionsModal() {
    const modal = $("#modal-suggestions");
    if (!modal) return;
    modal.classList.remove("hidden");
    renderSuggestMeta();
    const jdInput = $("#inp-suggest-jd");
    const atsJd = $("#inp-jd-text");
    if (jdInput && !jdInput.value && atsJd && atsJd.value) jdInput.value = atsJd.value;
    const out = $("#suggestions-output");
    if (out && !out.innerHTML.trim()) {
      out.innerHTML = '<div class="suggestions-empty">Pulsa «Analizar con IA local» para recibir sugerencias y mejoras.</div>';
    }
    if (!state.aiStatus) fetchAiStatus(false);
    if (!state.suggestionsDone) runSuggestions();
  }

  async function runSuggestions() {
    const btn = $("#btn-suggest-run");
    const out = $("#suggestions-output");
    const status = $("#suggestions-status");
    if (!state.master) return;
    if (btn) btn.disabled = true;
    const startedAt = Date.now();
    let ticker = null;
    if (status) {
      status.textContent = "Consultando a la IA local… 0 s";
      ticker = setInterval(() => {
        const secs = Math.round((Date.now() - startedAt) / 1000);
        status.textContent = `Consultando a la IA local… ${secs} s · en equipos sin GPU puede tardar 1–4 minutos`;
      }, 1000);
    }
    if (out) out.innerHTML = '<div class="suggestions-empty">Analizando tu CV con IA local…</div>';
    const sel = currentAiSelection();
    try {
      const data = await postJson("/api/ai/suggest", {
        master: state.master,
        presetId: state.master.activePresetId,
        lang: getActiveLang(),
        jobDescription: ($("#inp-suggest-jd") || {}).value || "",
        ...sel,
      });
      renderSuggestions(data);
      if (status) {
        status.textContent = `Análisis completado${
          data.elapsedSec != null ? ` en ${data.elapsedSec} s` : ""
        }.`;
      }
      state.suggestionsDone = true;
    } catch (err) {
      if (out) {
        out.innerHTML = `<div class="suggestions-empty" style="border-color:var(--ui-red);color:var(--ui-red);">${escHtml(
          err.message
        )}</div>`;
      }
      if (status) status.textContent = "";
    } finally {
      if (ticker) clearInterval(ticker);
      if (btn) btn.disabled = false;
      renderSuggestMeta();
    }
  }

  function renderSuggestions(data) {
    const out = $("#suggestions-output");
    if (!out) return;
    const s = (data && data.suggestions) || {};
    const score = Number(s.overall_score);
    const issues = Array.isArray(s.issues) ? s.issues : [];
    const strengths = Array.isArray(s.strengths) ? s.strengths : [];
    const wins = Array.isArray(s.quick_wins) ? s.quick_wins : [];
    const gaps = Array.isArray(s.keyword_gaps) ? s.keyword_gaps : [];
    const parts = [];

    if (Number.isFinite(score) && score > 0) {
      parts.push(`
        <div class="suggest-score-row">
          <div class="suggest-score-ring">${Math.round(score)}</div>
          <div class="suggest-score-text">
            <strong>${escHtml(s.verdict || "Evaluación global del CV")}</strong>
            ${escHtml(s.summary_line || "Puntuación estimada por la IA local (0-100).")}
          </div>
        </div>`);
    }

    if (s.suggested_headline || s.suggested_summary) {
      parts.push('<div class="suggest-section-title">Propuestas de texto (español base)</div>');
      if (s.suggested_headline) {
        parts.push(`
          <div class="suggest-proposal">
            <span class="label">Titular sugerido</span>
            <span class="value">${escHtml(s.suggested_headline)}</span>
            <div><button type="button" class="secondary-btn" data-apply-headline>Usar como titular base</button></div>
          </div>`);
      }
      if (s.suggested_summary) {
        parts.push(`
          <div class="suggest-proposal">
            <span class="label">Resumen sugerido</span>
            <span class="value">${escHtml(s.suggested_summary)}</span>
            <div><button type="button" class="secondary-btn" data-apply-summary>Usar como resumen base</button></div>
          </div>`);
      }
    }

    if (issues.length) {
      parts.push('<div class="suggest-section-title">Hallazgos accionables</div>');
      issues.forEach((it) => {
        const sevRaw = String((it && (it.severity || it.priority)) || "medium").toLowerCase();
        const sev = sevRaw.includes("high") || sevRaw.includes("alta") || sevRaw.includes("critic")
          ? "high"
          : sevRaw.includes("low") || sevRaw.includes("baja")
          ? "low"
          : "medium";
        parts.push(`
          <div class="suggestion-card ${sev}">
            <div class="suggestion-head">
              <span class="suggestion-title">${escHtml((it && it.title) || "Mejora detectada")}</span>
              <span class="suggestion-sev">${sev === "high" ? "Alta" : sev === "low" ? "Baja" : "Media"}</span>
            </div>
            <div class="suggestion-detail">${escHtml((it && it.detail) || "")}</div>
            ${it && it.example ? `<div class="suggestion-extra">Ejemplo: ${escHtml(it.example)}</div>` : ""}
          </div>`);
      });
    }

    if (strengths.length) {
      parts.push('<div class="suggest-section-title">Fortalezas detectadas</div>');
      parts.push(
        `<ul class="suggest-list">${strengths
          .map((x) => `<li>${escHtml(typeof x === "string" ? x : x && x.text)}</li>`)
          .join("")}</ul>`
      );
    }

    if (wins.length) {
      parts.push('<div class="suggest-section-title">Quick wins (rápidos de aplicar)</div>');
      parts.push(
        `<ul class="suggest-list">${wins
          .map((x) => `<li>${escHtml(typeof x === "string" ? x : x && x.text)}</li>`)
          .join("")}</ul>`
      );
    }

    if (gaps.length) {
      parts.push('<div class="suggest-section-title">Palabras clave ausentes</div>');
      parts.push(
        `<div class="kw-chips">${gaps
          .map((k) => `<span class="kw-chip miss">${escHtml(typeof k === "string" ? k : k && k.text)}</span>`)
          .join("")}</div>`
      );
    }

    if (s.ats_tip) {
      parts.push(`<div class="ai-callout"><strong>Consejo ATS:</strong> ${escHtml(s.ats_tip)}</div>`);
    }

    if (!parts.length) {
      const raw = (data && (data.raw || data.text)) || "La IA no devolvió un JSON reconocible.";
      parts.push(
        `<div class="suggestions-empty">No se pudo interpretar la respuesta de la IA. Respuesta recibida:</div><pre class="audit-raw-pre">${escHtml(
          String(raw).slice(0, 4000)
        )}</pre>`
      );
    }

    out.innerHTML = parts.join("");
    const applyH = out.querySelector("[data-apply-headline]");
    if (applyH) applyH.onclick = () => applySuggestionField("headline", s.suggested_headline);
    const applyS = out.querySelector("[data-apply-summary]");
    if (applyS) applyS.onclick = () => applySuggestionField("summary", s.suggested_summary);
  }

  function applySuggestionField(field, value) {
    if (!value) return;
    const isHeadline = field === "headline";
    if (!confirm(`¿Reemplazar tu ${isHeadline ? "titular" : "resumen"} base (ES) por la propuesta de la IA?\n\nPodrás deshacerlo con Ctrl+Z.`)) {
      return;
    }
    commitChange(
      () => {
        state.master.personal[field] = String(value).trim();
      },
      { reRenderEditors: true }
    );
    showToast(
      `Propuesta aplicada al ${isHeadline ? "titular" : "resumen"} base.` +
        (getActiveLang() === "es" ? " Recuerda pulsar <strong>Traducir</strong> para actualizar el inglés." : "")
    );
    refreshTranslationState();
  }

  /* ------------------------ Carta de Recomendación (SenseNova IA) ------------------------ */
  const _recState = {
    step: 1,
    mode: "full",
    questions: [],
    answers: {},
    offerContext: null,
    letter: null,
    guide: null,
    busy: false,
  };

  function renderRecMeta() {
    const el = $("#rec-ai-meta");
    if (!el || !state.master) return;
    const sel = currentAiSelection();
    const prov = providerById(sel.providerId);
    const model = aiModelLabel(sel);
    const preset = getActivePreset();
    el.innerHTML = [
      `<span class="t-badge cyan">${escHtml(getActiveLang().toUpperCase())}</span>`,
      `<span class="t-badge">${escHtml(preset ? preset.name : "Base")}</span>`,
      `<span class="t-badge">${escHtml((prov && prov.label) || sel.providerId)}</span>`,
      model ? `<span class="t-badge">🤖 ${escHtml(model)}</span>` : "",
    ].join("");
  }

  function setRecMode(mode) {
    _recState.mode = mode === "guide" ? "guide" : "full";
    $$(".rec-mode-card").forEach((card) => {
      const active = card.dataset.recMode === _recState.mode;
      card.classList.toggle("active", active);
      card.setAttribute("aria-pressed", active ? "true" : "false");
    });
    const genBtn = $("#btn-rec-generate");
    if (genBtn) {
      genBtn.textContent =
        _recState.mode === "full"
          ? "✨ Redactar carta completa"
          : "💡 Generar recomendaciones y guía";
    }
  }

  function setRecStep(step) {
    const target = Math.max(1, Math.min(3, Number(step) || 1));
    _recState.step = target;
    [1, 2, 3].forEach((n) => {
      const pane = $(`#rec-step-${n}`);
      if (pane) pane.classList.toggle("hidden", n !== target);
    });
    $$(".rec-step-pill").forEach((pill) => {
      const n = Number(pill.dataset.recStep || 0);
      pill.classList.toggle("active", n === target);
      pill.classList.toggle("done", n < target);
    });
  }

  function collectRecConfig() {
    return {
      mode: _recState.mode,
      relationship: ($("#sel-rec-relationship") || {}).value || "exjefatura",
      tone: ($("#sel-rec-tone") || {}).value || "formal",
      lang: ($("#sel-rec-lang") || {}).value || getActiveLang(),
      recommenderName: (($("#inp-rec-name") || {}).value || "").trim(),
      recommenderTitle: (($("#inp-rec-title") || {}).value || "").trim(),
      recommenderOrg: (($("#inp-rec-org") || {}).value || "").trim(),
      recommenderContact: (($("#inp-rec-contact") || {}).value || "").trim(),
      offerUrl: (($("#inp-rec-offer-url") || {}).value || "").trim(),
      extraContext: (($("#inp-rec-extra") || {}).value || "").trim(),
    };
  }

  function collectRecAnswers() {
    return (_recState.questions || []).map((q) => ({
      id: q.id,
      question: q.question,
      answer: (_recState.answers[q.id] || "").trim(),
    }));
  }

  function openRecLetterModal() {
    const modal = $("#modal-rec-letter");
    if (!modal || !state.master) return;
    modal.classList.remove("hidden");
    const langSel = $("#sel-rec-lang");
    if (langSel && _recState.step === 1) {
      const curLang = getActiveLang();
      if (["es", "en", "pt"].includes(curLang)) langSel.value = curLang;
    }
    setRecMode(_recState.mode);
    setRecStep(_recState.step || 1);
    renderRecMeta();
    if (!state.aiStatus) fetchAiStatus(false);
  }

  function renderRecQuestions() {
    const offerEl = $("#rec-offer-status");
    if (offerEl) {
      const ctx = _recState.offerContext;
      if (ctx && ctx.status && ctx.status !== "empty" && ctx.message) {
        offerEl.className = `rec-banner ${ctx.ok ? "ok" : "warn"}`;
        const titlePart = ctx.title ? ` (${ctx.title})` : "";
        offerEl.textContent = `${ctx.message}${titlePart}`;
        offerEl.classList.remove("hidden");
      } else {
        offerEl.classList.add("hidden");
        offerEl.textContent = "";
      }
    }

    const listEl = $("#rec-questions-list");
    if (!listEl) return;
    const questions = _recState.questions || [];
    if (!questions.length) {
      listEl.innerHTML = '<div class="suggestions-empty">No se recibieron preguntas. Puedes volver o generar directamente.</div>';
      return;
    }
    listEl.innerHTML = questions
      .map((q, idx) => {
        const opts = Array.isArray(q.quick_options) ? q.quick_options : [];
        const chipsHtml = opts.length
          ? `<div class="rec-chips-row">${opts
              .map(
                (opt) =>
                  `<button type="button" class="rec-chip" data-rec-q-opt="${escHtml(q.id)}" data-opt-val="${escHtml(opt)}">+ ${escHtml(opt)}</button>`
              )
              .join("")}</div>`
          : "";
        const val = _recState.answers[q.id] || "";
        return `
          <div class="rec-q-card">
            <div class="rec-q-title">${idx + 1}. ${escHtml(q.question)}</div>
            ${q.why ? `<div class="rec-q-why">${escHtml(q.why)}</div>` : ""}
            ${chipsHtml}
            <textarea class="rec-q-input" rows="2" data-rec-q-input="${escHtml(q.id)}" placeholder="${escHtml(q.placeholder || "Escribe tu respuesta breve...")}">${escHtml(val)}</textarea>
          </div>`;
      })
      .join("");

    listEl.querySelectorAll("[data-rec-q-input]").forEach((ta) => {
      ta.addEventListener("input", () => {
        _recState.answers[ta.dataset.recQInput] = ta.value;
      });
    });

    listEl.querySelectorAll("[data-rec-q-opt]").forEach((btn) => {
      btn.onclick = () => {
        const qid = btn.dataset.recQOpt;
        const opt = btn.dataset.optVal || "";
        const ta = listEl.querySelector(`[data-rec-q-input="${CSS.escape(qid)}"]`);
        if (!ta) return;
        const cur = ta.value.trim();
        ta.value = cur ? (cur.includes(opt) ? cur : `${cur}; ${opt}`) : opt;
        _recState.answers[qid] = ta.value;
        ta.focus();
      };
    });
  }

  function setRecBusy(busy, statusSelector, msg) {
    _recState.busy = busy;
    [
      "#btn-rec-ask-questions",
      "#btn-rec-skip-questions",
      "#btn-rec-regen-questions",
      "#btn-rec-generate",
      "#btn-rec-apply-refine",
      "#btn-rec-switch-to-full",
      "#btn-rec-download-pdf",
      "#btn-rec-guide-download-pdf",
    ].forEach((sel) => {
      const el = $(sel);
      if (el) el.disabled = busy;
    });
    if (statusSelector) {
      const st = $(statusSelector);
      if (st) st.textContent = msg || "";
    }
  }

  async function requestRecQuestions(statusSelector) {
    if (!state.master || _recState.busy) return;
    const stTarget = statusSelector || "#rec-step1-status";
    const startedAt = Date.now();
    let ticker = null;
    setRecBusy(true, stTarget, "SenseNova analizando tu perfil y preparando preguntas… 0 s");
    ticker = setInterval(() => {
      const secs = Math.round((Date.now() - startedAt) / 1000);
      const st = $(stTarget);
      if (st) st.textContent = `SenseNova analizando tu perfil y preparando preguntas… ${secs} s`;
    }, 1000);

    try {
      const cfg = collectRecConfig();
      const data = await postJson("/api/ai/recommendation/questions", {
        master: state.master,
        presetId: state.master.activePresetId,
        lang: getActiveLang(),
        config: cfg,
        ...currentAiSelection(),
      });
      _recState.offerContext = data.offerContext || null;
      _recState.questions = Array.isArray(data.questions) ? data.questions : [];
      const nextAnswers = {};
      _recState.questions.forEach((q) => {
        nextAnswers[q.id] = _recState.answers[q.id] || "";
      });
      _recState.answers = nextAnswers;

      const introEl = $("#rec-questions-intro");
      if (introEl) introEl.textContent = data.intro || "Responde lo que estimes relevante para personalizar la carta.";
      renderRecQuestions();
      setRecStep(2);
      const st2 = $("#rec-step2-status");
      if (st2) {
        st2.textContent = `Preguntas listas${data.elapsedSec != null ? ` en ${data.elapsedSec} s` : ""}.`;
      }
      if (stTarget === "#rec-step1-status") {
        const st1 = $("#rec-step1-status");
        if (st1) st1.textContent = "";
      }
    } catch (err) {
      const st = $(stTarget);
      if (st) st.textContent = err.message || "Error al generar preguntas.";
      showToast(escHtml(err.message || "No se pudieron generar las preguntas."));
    } finally {
      if (ticker) clearInterval(ticker);
      setRecBusy(false);
      renderRecMeta();
    }
  }

  function renderFullLetterResult(data) {
    const letter = (data && data.letter) || {};
    _recState.letter = letter;
    const fullWrap = $("#rec-result-full");
    const guideWrap = $("#rec-result-guide");
    if (guideWrap) guideWrap.classList.add("hidden");
    if (fullWrap) fullWrap.classList.remove("hidden");

    const hlEl = $("#rec-full-highlights");
    if (hlEl) {
      const highlights = Array.isArray(letter.highlights_used) ? letter.highlights_used : [];
      const chips = highlights.length
        ? `<div class="kw-chips">${highlights.map((h) => `<span class="kw-chip">${escHtml(h)}</span>`).join("")}</div>`
        : "";
      const tip = letter.review_tip
        ? `<div class="muted-small"><strong>Consejo antes de enviar:</strong> ${escHtml(letter.review_tip)}</div>`
        : "";
      hlEl.innerHTML = (chips || tip) ? `${chips}${tip}` : "";
      hlEl.classList.toggle("hidden", !chips && !tip);
    }

    const setVal = (sel, val) => {
      const el = $(sel);
      if (el) el.value = val || "";
    };
    setVal("#inp-rec-out-date", letter.date_line);
    setVal("#inp-rec-out-recipient", letter.recipient_line);
    setVal("#inp-rec-out-subject", letter.subject_line);
    setVal("#inp-rec-out-salutation", letter.salutation);
    const paras = Array.isArray(letter.paragraphs) ? letter.paragraphs : [];
    setVal("#inp-rec-out-body", paras.join("\n\n"));
    setVal("#inp-rec-out-closing", letter.closing);
    setVal("#inp-rec-out-sig-name", letter.signature_name);
    setVal("#inp-rec-out-sig-title", letter.signature_title);
    setVal("#inp-rec-out-sig-org", letter.signature_org);
    setVal("#inp-rec-out-sig-contact", letter.signature_contact);
  }

  function renderGuideResult(data) {
    const guide = (data && data.guide) || {};
    _recState.guide = guide;
    const fullWrap = $("#rec-result-full");
    const guideWrap = $("#rec-result-guide");
    if (fullWrap) fullWrap.classList.add("hidden");
    if (guideWrap) guideWrap.classList.remove("hidden");

    const out = $("#rec-guide-content");
    if (!out) return;
    const blocks = [];

    if (guide.strategy_summary) {
      blocks.push(`
        <div class="rec-guide-card">
          <h4>🎯 Estrategia recomendada</h4>
          <p>${escHtml(guide.strategy_summary)}</p>
        </div>`);
    }

    const strengths = Array.isArray(guide.key_strengths) ? guide.key_strengths : [];
    if (strengths.length) {
      blocks.push(`
        <div class="rec-guide-card">
          <h4>💪 Fortalezas clave y cómo expresarlas</h4>
          ${strengths
            .map(
              (s) => `
                <div class="rec-strength-item">
                  <strong>${escHtml(s.title)}</strong>
                  ${s.evidence ? `<div class="muted-small">Evidencia: ${escHtml(s.evidence)}</div>` : ""}
                  ${s.how_to_frame ? `<div>Cómo redactarlo: ${escHtml(s.how_to_frame)}</div>` : ""}
                </div>`
            )
            .join("")}
        </div>`);
    }

    const sections = Array.isArray(guide.sections_guide) ? guide.sections_guide : [];
    if (sections.length) {
      blocks.push(
        sections
          .map((sec) => {
            const tips = Array.isArray(sec.tips) ? sec.tips : [];
            const starters = Array.isArray(sec.starter_phrases) ? sec.starter_phrases : [];
            return `
              <div class="rec-guide-card">
                <h4>${escHtml(sec.title)}</h4>
                ${sec.goal ? `<p><strong>Objetivo:</strong> ${escHtml(sec.goal)}</p>` : ""}
                ${tips.length ? `<ul class="suggest-list">${tips.map((t) => `<li>${escHtml(t)}</li>`).join("")}</ul>` : ""}
                ${
                  starters.length
                    ? `<div class="muted-small" style="margin-top:6px;">Haz clic en una frase sugerida para añadirla a tu borrador:</div>` +
                      starters
                        .map(
                          (ph) =>
                            `<button type="button" class="rec-starter-btn" data-starter-phrase="${escHtml(ph)}">+ “${escHtml(ph)}”</button>`
                        )
                        .join("")
                    : ""
                }
              </div>`;
          })
          .join("")
      );
    }

    const avoid = Array.isArray(guide.avoid_list) ? guide.avoid_list : [];
    const checklist = Array.isArray(guide.recommender_checklist) ? guide.recommender_checklist : [];
    if (avoid.length || checklist.length) {
      blocks.push(`
        <div class="rec-guide-card">
          ${avoid.length ? `<h4>⚠️ Qué evitar</h4><ul class="suggest-list">${avoid.map((a) => `<li>${escHtml(a)}</li>`).join("")}</ul>` : ""}
          ${checklist.length ? `<h4 style="margin-top:10px;">✅ Checklist con quien recomienda</h4><ul class="suggest-list">${checklist.map((c) => `<li>${escHtml(c)}</li>`).join("")}</ul>` : ""}
        </div>`);
    }

    out.innerHTML = blocks.join("") || '<div class="suggestions-empty">No se recibieron recomendaciones estructuradas.</div>';

    out.querySelectorAll("[data-starter-phrase]").forEach((btn) => {
      btn.onclick = () => {
        const draft = $("#inp-rec-guide-draft");
        if (!draft) return;
        const phrase = btn.dataset.starterPhrase || "";
        const cur = draft.value.trim();
        draft.value = cur ? `${cur}\n\n${phrase}` : phrase;
        draft.focus();
      };
    });
  }

  async function generateRecOutput(opts = {}) {
    if (!state.master || _recState.busy) return;
    const { refinement = "", forceMode = null, statusSelector = null, skipQuestions = false } = opts;
    if (forceMode) setRecMode(forceMode);
    if (skipQuestions) {
      _recState.questions = [];
      _recState.answers = {};
    }

    const stTarget = statusSelector || (_recState.step === 3 ? "#rec-step3-status" : _recState.step === 2 ? "#rec-step2-status" : "#rec-step1-status");
    const startedAt = Date.now();
    let ticker = null;
    const actionLabel =
      _recState.mode === "full"
        ? refinement
          ? "Refinando carta con SenseNova…"
          : "Redactando carta con SenseNova…"
        : "Generando recomendaciones y guía con SenseNova…";
    setRecBusy(true, stTarget, `${actionLabel} 0 s`);
    ticker = setInterval(() => {
      const secs = Math.round((Date.now() - startedAt) / 1000);
      const st = $(stTarget);
      if (st) st.textContent = `${actionLabel} ${secs} s`;
    }, 1000);

    try {
      const cfg = collectRecConfig();
      const previousDraft = refinement && _recState.mode === "full" ? readFullEditorAsLetter() : null;
      const offerText = (_recState.offerContext && _recState.offerContext.text) || "";
      const data = await postJson("/api/ai/recommendation/generate", {
        master: state.master,
        presetId: state.master.activePresetId,
        lang: getActiveLang(),
        config: cfg,
        answers: skipQuestions ? [] : collectRecAnswers(),
        refinement,
        previousDraft,
        offerContextText: offerText,
        ...currentAiSelection(),
      });

      if (data.mode === "guide") {
        renderGuideResult(data);
      } else {
        renderFullLetterResult(data);
      }
      setRecStep(3);
      const st3 = $("#rec-step3-status");
      if (st3) {
        st3.textContent = `Listo con ${data.model || "SenseNova"}${data.elapsedSec != null ? ` en ${data.elapsedSec} s` : ""}.`;
      }
      if (stTarget !== "#rec-step3-status") {
        const prevSt = $(stTarget);
        if (prevSt) prevSt.textContent = "";
      }
    } catch (err) {
      const st = $(stTarget);
      if (st) st.textContent = err.message || "Error al generar resultado.";
      showToast(escHtml(err.message || "No se pudo completar la solicitud."));
    } finally {
      if (ticker) clearInterval(ticker);
      setRecBusy(false);
      renderRecMeta();
    }
  }

  function readFullEditorAsLetter() {
    const bodyRaw = (($("#inp-rec-out-body") || {}).value || "").trim();
    const paragraphs = bodyRaw
      ? bodyRaw.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean)
      : [];
    const letter = {
      date_line: (($("#inp-rec-out-date") || {}).value || "").trim(),
      recipient_line: (($("#inp-rec-out-recipient") || {}).value || "").trim(),
      subject_line: (($("#inp-rec-out-subject") || {}).value || "").trim(),
      salutation: (($("#inp-rec-out-salutation") || {}).value || "").trim(),
      paragraphs,
      body: bodyRaw,
      closing: (($("#inp-rec-out-closing") || {}).value || "").trim(),
      signature_name: (($("#inp-rec-out-sig-name") || {}).value || "").trim(),
      signature_title: (($("#inp-rec-out-sig-title") || {}).value || "").trim(),
      signature_org: (($("#inp-rec-out-sig-org") || {}).value || "").trim(),
      signature_contact: (($("#inp-rec-out-sig-contact") || {}).value || "").trim(),
    };
    const blocks = [
      letter.date_line,
      [letter.recipient_line, letter.subject_line].filter(Boolean).join("\n"),
      letter.salutation,
      ...letter.paragraphs,
      letter.closing,
      [letter.signature_name, letter.signature_title, letter.signature_org, letter.signature_contact]
        .filter(Boolean)
        .join("\n"),
    ].filter(Boolean);
    letter.plain_text = blocks.join("\n\n");
    return letter;
  }

  function buildLetterPayloadFromGuideDraft() {
    const draftRaw = (($("#inp-rec-guide-draft") || {}).value || "").trim();
    const cfg = collectRecConfig();
    const paragraphs = draftRaw
      ? draftRaw.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean)
      : [];
    return {
      date_line: "",
      recipient_line: cfg.lang === "en" ? "To Whom It May Concern," : cfg.lang === "pt" ? "A quem possa interessar," : "A quien corresponda,",
      subject_line: cfg.lang === "en" ? "Letter of Recommendation" : cfg.lang === "pt" ? "Carta de Recomendação" : "Carta de Recomendación Profesional",
      salutation: "",
      paragraphs,
      closing: cfg.lang === "en" ? "Sincerely," : cfg.lang === "pt" ? "Atenciosamente," : "Atentamente,",
      signature_name: cfg.recommenderName || "[Nombre de quien recomienda]",
      signature_title: cfg.recommenderTitle || "",
      signature_org: cfg.recommenderOrg || "",
      signature_contact: cfg.recommenderContact || "",
    };
  }

  async function copyRecText(text, label) {
    const clean = (text || "").trim();
    if (!clean) {
      showToast("No hay texto para copiar todavía.");
      return;
    }
    try {
      await navigator.clipboard.writeText(clean);
      showToast(`${label} copiado al portapapeles.`);
    } catch (err) {
      showToast("No se pudo copiar automáticamente al portapapeles.");
    }
  }

  async function downloadRecLetterPdf(fromGuideDraft = false) {
    if (_recState.busy) return;
    const letter = fromGuideDraft ? buildLetterPayloadFromGuideDraft() : readFullEditorAsLetter();
    if (!letter.paragraphs || !letter.paragraphs.length) {
      showToast("Escribe o genera el contenido de la carta antes de descargar el PDF.");
      return;
    }
    const cfg = collectRecConfig();
    const candidateName = (state.master && state.master.personal && state.master.personal.fullName) || "";
    const paperSize = (state.master && state.master.layout && state.master.layout.paperSize) || "letter";
    setRecBusy(true, "#rec-step3-status", "Generando PDF formal…");
    try {
      const res = await fetch("/api/ai/recommendation/pdf", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          letter,
          candidateName,
          lang: cfg.lang,
          paperSize,
        }),
      });
      if (!res.ok) {
        let msg = `Error HTTP ${res.status}`;
        try {
          const errJson = await res.json();
          if (errJson && errJson.error) msg = errJson.error;
        } catch (_) {}
        throw new Error(msg);
      }
      const blob = await res.blob();
      const disp = res.headers.get("Content-Disposition") || "";
      const match = /filename="([^"]+)"/i.exec(disp);
      const filename = (match && match[1]) || "Carta_Recomendacion.pdf";
      const blobUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(blobUrl), 1500);
      showToast(`PDF descargado: <strong>${escHtml(filename)}</strong>`);
      const st3 = $("#rec-step3-status");
      if (st3) st3.textContent = `PDF generado: ${filename}`;
    } catch (err) {
      const st3 = $("#rec-step3-status");
      if (st3) st3.textContent = err.message || "Error al generar el PDF.";
      showToast(escHtml(err.message || "No se pudo exportar el PDF."));
    } finally {
      setRecBusy(false);
    }
  }

  /* ------------------------ Mapeo Laboral (Chile) con Gemini ------------------------ */
  let _geminiUsageMap = {};
  let _jobSearchConfigured = false;

  function selectedGeminiModel() {
    const sel = $("#sel-gemini-model-top");
    return (sel && sel.value) || localStorage.getItem(GEMINI_MODEL_KEY) || DEFAULT_GEMINI_MODEL;
  }

  function updateGeminiUsageBadge() {
    const badge = $("#gemini-usage-badge");
    const dot = $("#gemini-dot");
    if (!badge) return;
    const model = selectedGeminiModel();
    const info = _geminiUsageMap && _geminiUsageMap[model];
    if (!info) {
      badge.textContent = "— rest.";
      badge.title = "Pulsa ↻ para consultar usos diarios restantes de Gemini.";
      return;
    }
    if (info.exhausted) {
      badge.textContent = "0 rest.";
      badge.title = `${model} · Cuota diaria agotada (HTTP 429). Se reinicia al final del día.`;
      if (dot) dot.className = "ai-dot err";
    } else {
      badge.textContent = `${info.remaining} rest.`;
      badge.title = `${model} · Estimado restante hoy: ${info.remaining} de ${info.dailyLimit} (usados: ${info.used}). Cuota exacta en aistudio.google.com/rate-limit.`;
      if (dot) dot.className = "ai-dot ok";
    }
  }

  async function loadGeminiModels(forceRefresh = false) {
    const sel = $("#sel-gemini-model-top");
    const wheel = $("#btn-gemini-refresh-top");
    if (!sel) return;
    if (wheel && forceRefresh) wheel.classList.add("spinning");
    try {
      const res = await fetch(`/api/jobs/models${forceRefresh ? "?refresh=1" : ""}`);
      const data = await res.json();
      _jobSearchConfigured = Boolean(data.configured);
      const models = Array.isArray(data.models) ? data.models : [];
      const saved = localStorage.getItem(GEMINI_MODEL_KEY) || data.defaultModel || DEFAULT_GEMINI_MODEL;
      sel.innerHTML = models
        .map((m) => `<option value="${escHtml(m.id)}">${escHtml(m.label || m.id)}</option>`)
        .join("");
      if (models.some((m) => m.id === saved)) {
        sel.value = saved;
      } else if (models.length) {
        sel.value = models[0].id;
      }
      localStorage.setItem(GEMINI_MODEL_KEY, sel.value || DEFAULT_GEMINI_MODEL);
      if (data.usage && data.usage.models) {
        _geminiUsageMap = data.usage.models;
      }
      updateGeminiUsageBadge();
      if (forceRefresh) showToast("Usos diarios restantes de Gemini actualizados.");
    } catch (err) {
      sel.innerHTML = `<option value="${DEFAULT_GEMINI_MODEL}">Gemini 3.5 Flash Lite</option>`;
      updateGeminiUsageBadge();
    } finally {
      if (wheel) wheel.classList.remove("spinning");
    }
  }

  function renderJobSearchMeta() {
    const el = $("#job-search-meta");
    if (!el || !state.master) return;
    const preset = getActivePreset();
    const model = selectedGeminiModel();
    el.innerHTML = [
      `<span class="t-badge cyan">Chile</span>`,
      `<span class="t-badge">🎯 Enfoque: ${escHtml(preset ? preset.name : "Base")}</span>`,
      `<span class="t-badge">🤖 ${escHtml(model)}</span>`,
    ].join("");
  }

  function syncJobLockState() {
    const lockBox = $("#job-search-lock");
    const contentBox = $("#job-search-content");
    if (!lockBox || !contentBox) return;
    const unlocked = Boolean(_jobSearchConfigured);
    lockBox.classList.toggle("hidden", unlocked);
    contentBox.classList.toggle("hidden", !unlocked);
  }

  let _jobKeywords = [];
  let _jobKeywordsPreset = "";
  let _jobHomeCoords = null;
  let _jobTransportMode = localStorage.getItem(JOBS_TRANSPORT_KEY) || "transit";
  let _addrSuggestTimer = null;

  function formatDurationToken(minutes) {
    const mins = Math.max(1, Math.round(minutes));
    if (mins < 60) return `${mins}m`;
    const h = Math.floor(mins / 60);
    const rem = mins % 60;
    return rem === 0 ? `${h}h` : `${h}h ${String(rem).padStart(2, "0")}m`;
  }

  function formatTravelTimeRange(kmVal, mode) {
    const dist = Math.max(0.5, Number(kmVal) || 20);
    const isCar = mode === "car";
    const minM = isCar ? Math.max(5, Math.round(dist * 1.8)) : Math.max(8, Math.round(dist * 3.0));
    const maxM = isCar ? Math.max(minM + 5, Math.round(dist * 3.0)) : Math.max(minM + 8, Math.round(dist * 4.8));
    if (maxM < 60) return `${minM}–${maxM} min`;
    return `${formatDurationToken(minM)}–${formatDurationToken(maxM)}`;
  }

  function updateJobRadiusTimeHint() {
    const inp = $("#inp-job-radius-km");
    const hint = $("#job-radius-time-hint");
    if (!inp || !hint) return;
    const km = Math.max(1, Number(inp.value) || 20);
    localStorage.setItem(JOBS_RADIUS_KEY, String(km));
    hint.textContent = `(${formatTravelTimeRange(km, _jobTransportMode)})`;
  }

  function setJobTransportMode(mode) {
    _jobTransportMode = mode === "car" ? "car" : "transit";
    localStorage.setItem(JOBS_TRANSPORT_KEY, _jobTransportMode);
    const btnT = $("#btn-mode-transit");
    const btnC = $("#btn-mode-car");
    if (btnT) {
      btnT.classList.toggle("active", _jobTransportMode === "transit");
      btnT.setAttribute("aria-pressed", _jobTransportMode === "transit" ? "true" : "false");
    }
    if (btnC) {
      btnC.classList.toggle("active", _jobTransportMode === "car");
      btnC.setAttribute("aria-pressed", _jobTransportMode === "car" ? "true" : "false");
    }
    updateJobRadiusTimeHint();
  }

  function renderJobKeywordsChips() {
    const box = $("#job-keywords-chips");
    const regenBtn = $("#btn-job-regen-kw");
    if (regenBtn) {
      regenBtn.textContent = _jobKeywords.length ? "↻ Regenerar" : "✨ Generar con SenseNova";
    }
    if (!box) return;
    if (!_jobKeywords.length) {
      box.innerHTML = '<span class="muted-small">Se generarán con SenseNova al pulsar Buscar…</span>';
      return;
    }
    box.innerHTML = _jobKeywords
      .map(
        (kw, idx) =>
          `<span class="job-kw-chip">${escHtml(kw)}<button type="button" data-rm-job-kw="${idx}" aria-label="Quitar ${escHtml(kw)}">×</button></span>`
      )
      .join("");
    box.querySelectorAll("[data-rm-job-kw]").forEach((btn) => {
      btn.onclick = () => {
        const idx = Number(btn.dataset.rmJobKw);
        _jobKeywords.splice(idx, 1);
        renderJobKeywordsChips();
      };
    });
  }

  function addJobKeyword(raw) {
    const val = String(raw || "").trim();
    if (!val) return;
    if (_jobKeywords.some((k) => k.toLowerCase() === val.toLowerCase())) return;
    _jobKeywords.push(val);
    renderJobKeywordsChips();
  }

  async function loadJobKeywords(forceRefresh = false) {
    if (!_jobSearchConfigured || !state.master) return;
    const curPreset = `${state.master.activePresetId || "base"}|${getActiveLang()}`;
    if (!forceRefresh && _jobKeywords.length && _jobKeywordsPreset === curPreset) {
      renderJobKeywordsChips();
      return;
    }
    const box = $("#job-keywords-chips");
    if (box) box.innerHTML = '<span class="muted-small">Generando etiquetas desde tu Enfoque…</span>';
    try {
      const data = await postJson("/api/jobs/keywords", {
        master: state.master,
        presetId: state.master.activePresetId,
        lang: getActiveLang(),
        refresh: forceRefresh,
        ...currentAiSelection(),
      });
      _jobKeywords = Array.isArray(data.keywords) ? data.keywords : [];
      _jobKeywordsPreset = curPreset;
      renderJobKeywordsChips();
      fetchAiStatus(false);
    } catch (err) {
      renderJobKeywordsChips();
    }
  }

  function restoreSavedJobLocationPrefs() {
    const addrInp = $("#inp-job-address");
    if (addrInp && !addrInp.value) {
      addrInp.value = localStorage.getItem(JOBS_ADDR_KEY) || "";
    }
    try {
      const savedCoords = JSON.parse(localStorage.getItem(JOBS_COORDS_KEY) || "null");
      if (savedCoords && savedCoords.lat && savedCoords.lon) {
        _jobHomeCoords = savedCoords;
      }
    } catch (err) {
      _jobHomeCoords = null;
    }
    const radInp = $("#inp-job-radius-km");
    if (radInp) {
      const savedRad = localStorage.getItem(JOBS_RADIUS_KEY);
      radInp.value = savedRad || "20";
    }
    const sortSel = $("#sel-job-sort");
    if (sortSel) {
      let savedSort = "";
      try { savedSort = localStorage.getItem(JOBS_SORT_KEY) || ""; } catch (e) {}
      sortSel.value = ["match", "freshness", "strategic"].includes(savedSort) ? savedSort : "match";
    }
    setJobTransportMode(localStorage.getItem(JOBS_TRANSPORT_KEY) || "transit");
  }

  function hideAddressSuggestions() {
    const pop = $("#job-address-suggestions");
    if (pop) pop.classList.add("hidden");
  }

  async function fetchAddressSuggestions(query) {
    const pop = $("#job-address-suggestions");
    if (!pop || !_jobSearchConfigured || query.trim().length < 4) {
      hideAddressSuggestions();
      return;
    }
    try {
      const res = await fetch(
        `/api/jobs/geocode?q=${encodeURIComponent(query.trim())}`
      );
      if (!res.ok) {
        hideAddressSuggestions();
        return;
      }
      const data = await res.json();
      const hits = Array.isArray(data.results) ? data.results : [];
      if (!hits.length) {
        hideAddressSuggestions();
        return;
      }
      pop.innerHTML = hits
        .map(
          (h, idx) =>
            `<button type="button" class="address-suggestion-item" data-addr-idx="${idx}">${escHtml(h.label)}</button>`
        )
        .join("");
      pop.classList.remove("hidden");
      pop.querySelectorAll("[data-addr-idx]").forEach((btn) => {
        btn.onclick = () => {
          const hit = hits[Number(btn.dataset.addrIdx)];
          if (!hit) return;
          const inp = $("#inp-job-address");
          if (inp) inp.value = hit.label;
          _jobHomeCoords = { lat: hit.lat, lon: hit.lon };
          localStorage.setItem(JOBS_ADDR_KEY, hit.label);
          localStorage.setItem(JOBS_COORDS_KEY, JSON.stringify(_jobHomeCoords));
          hideAddressSuggestions();
        };
      });
    } catch (err) {
      hideAddressSuggestions();
    }
  }

  let _knownCrmUrls = new Set();
  let _careerHubSummary = null;

  function renderTimingBannerEl(el, timing) {
    if (!el || !timing) return;
    el.className = `timing-banner ${escHtml(timing.status || "good")}`;
    el.classList.remove("hidden");
    el.innerHTML = `
      <div class="timing-banner-main">
        <strong>${escHtml(timing.badge || "Ventana de postulación")} · ${escHtml(timing.localTimeText || "")}</strong>
        <span>${escHtml(timing.detail || "")}</span>
      </div>`;
  }

  async function refreshTimingAndKnownUrls() {
    try {
      const data = await fetch("/api/applications").then((r) => r.json());
      if (data && data.ok) {
        _careerHubSummary = data;
        _knownCrmUrls = new Set((data.knownUrls || []).map((u) => String(u).toLowerCase()));
        if (data.timing) {
          renderTimingBannerEl($("#job-timing-banner"), data.timing);
          renderTimingBannerEl($("#hub-timing-banner"), data.timing);
        }
      }
    } catch (e) {}
  }

  async function openJobSearchModal() {
    const modal = $("#modal-job-search");
    if (!modal) return;
    modal.classList.remove("hidden");
    renderJobSearchMeta();
    await loadGeminiModels(false);
    syncJobLockState();
    restoreSavedJobLocationPrefs();
    hideAddressSuggestions();
    refreshTimingAndKnownUrls();
    if (_jobSearchConfigured) {
      const curPreset = `${state.master.activePresetId || "base"}|${getActiveLang()}`;
      if (_jobKeywordsPreset && _jobKeywordsPreset !== curPreset) {
        _jobKeywords = [];
        _jobKeywordsPreset = "";
      }
      renderJobKeywordsChips();
    }
  }

  let _lastJobsFound = [];

  async function runJobSearch() {
    if (!state.master) return;
    const btn = $("#btn-job-search-run");
    const status = $("#job-search-status");
    const out = $("#job-search-results");
    if (!_jobSearchConfigured) {
      syncJobLockState();
      return;
    }
    if (btn) btn.disabled = true;

    const curPreset = `${state.master.activePresetId || "base"}|${getActiveLang()}`;
    if (!_jobKeywords.length || (_jobKeywordsPreset && _jobKeywordsPreset !== curPreset)) {
      if (status) status.textContent = "Extrayendo etiquetas de tu Enfoque con IA…";
      await loadJobKeywords(false);
    }

    if (status) status.textContent = "Buscando ofertas reales en portales de Chile…";
    if (out) out.innerHTML = '<div class="suggestions-empty">Consultando ofertas y evaluando compatibilidad con tu Enfoque de CV…</div>';

    const homeAddress = (($("#inp-job-address") || {}).value || "").trim();
    localStorage.setItem(JOBS_ADDR_KEY, homeAddress);

    const filters = {
      salaryMin: ($("#inp-job-sal-min") || {}).value || "",
      salaryMax: ($("#inp-job-sal-max") || {}).value || "",
      maxAgeDays: Number(($("#inp-job-max-days") || {}).value || 14),
      sortBy: ($("#sel-job-sort") || {}).value || "match",
      allowExceptions: Boolean(($("#chk-job-exceptions") || {}).checked),
      homeAddress,
      homeLat: _jobHomeCoords ? _jobHomeCoords.lat : null,
      homeLon: _jobHomeCoords ? _jobHomeCoords.lon : null,
      maxDistanceKm: ($("#inp-job-radius-km") || {}).value || "20",
      transportMode: _jobTransportMode,
      modality: ($("#sel-job-modality") || {}).value || "cualquiera",
      keywords: [..._jobKeywords],
    };

    try {
      const data = await postJson("/api/jobs/search", {
        master: state.master,
        presetId: state.master.activePresetId,
        lang: getActiveLang(),
        geminiModel: selectedGeminiModel(),
        filters,
      });
      _lastJobsFound = Array.isArray(data.jobs) ? data.jobs : [];
      renderJobSearchResults(data);
      if (status) {
        status.textContent = `${_lastJobsFound.length} oferta(s) evaluada(s) con ${data.model || selectedGeminiModel()}.`;
      }
    } catch (err) {
      if (out) {
        out.innerHTML = `<div class="suggestions-empty" style="border-color:var(--ui-red);color:var(--ui-red);">${escHtml(err.message)}</div>`;
      }
      if (status) status.textContent = "";
    } finally {
      if (btn) btn.disabled = false;
      renderJobSearchMeta();
      loadGeminiModels(false);
    }
  }

  function normalizeJobUrl(url) {
    const raw = String(url || "").trim();
    if (!raw) return "";
    return raw.replace(/^https?:\/\/(?:www\.)?bne\.gob\.cl(\/ofertas\/\d+)/i, "https://www.bne.cl$1");
  }

  function renderJobSearchResults(data) {
    const out = $("#job-search-results");
    if (!out) return;
    const rawJobs = Array.isArray(data && data.jobs) ? data.jobs : [];
    const hideKnown = Boolean(($("#chk-job-hide-known") || {}).checked);
    const jobs = hideKnown
      ? rawJobs.filter((j) => {
          const nu = normalizeJobUrl(j.url).split("#")[0].replace(/\/+$/, "").toLowerCase();
          return !nu || !_knownCrmUrls.has(nu);
        })
      : rawJobs;
    if (!jobs.length) {
      out.innerHTML = rawJobs.length
        ? '<div class="suggestions-empty">Todas las ofertas encontradas ya están guardadas o postuladas en tu CRM. Desmarca "Ocultar ofertas ya guardadas" para verlas.</div>'
        : '<div class="suggestions-empty">No se encontraron ofertas coincidentes con los filtros actuales. Prueba ampliar palabras clave, días o tiempo de viaje.</div>';
      return;
    }
    const hiddenCount = rawJobs.length - jobs.length;
    const hiddenNote = hiddenCount > 0 ? ` (${hiddenCount} oculta(s) por ya estar en tu CRM)` : "";
    const noteHtml = (data && data.note ? `<div class="muted-small">${escHtml(data.note + hiddenNote)}</div>` : "");
    const cardsHtml = jobs
      .map((j) => {
        const origIdx = _lastJobsFound.indexOf(j);
        const excReasonText = j.exceptionReason ? ` (${escHtml(j.exceptionReason)})` : "";
        const excBadge = j.isExceptionHighlight
          ? `<span class="t-badge" style="border-color:rgba(245,158,11,.6);color:#fbbf24;">★ Excepción destacada${excReasonText}</span>`
          : "";
        const tierCls = j.commuteTier === "green"
          ? "commute-green"
          : j.commuteTier === "yellow"
            ? "commute-yellow"
            : j.commuteTier === "red"
              ? "commute-red"
              : "";
        const distPill = j.distanceKmApprox
          ? `<span class="job-key-pill travel ${tierCls}">📍 ${escHtml(j.distanceKmApprox)}</span>`
          : (j.commuteTier === "remote" ? `<span class="job-key-pill travel commute-green">🏠 100% Remoto</span>` : "");
        const salaryVal = j.salaryText || "Sueldo no especificado";
        const isUnspecifiedSal = salaryVal.toLowerCase().includes("no especificado");
        const ageLabel = j.ageBadgeText || j.publishedText || "Reciente";
        const dateTip = j.publishedDateText
          || (j.publishedText && j.publishedText !== ageLabel ? `Publicado: ${j.publishedText}` : "Fecha exacta no informada por el portal");
        const jobUrl = normalizeJobUrl(j.url);
        const linkBtn = jobUrl
          ? `<a class="cta-btn small job-open-link-btn" href="${escHtml(jobUrl)}" target="_blank" rel="noopener noreferrer">Ver oferta ↗</a>`
          : "";
        return `
          <div class="job-card ${j.isExceptionHighlight ? "is-exception" : ""}">
            <div class="job-card-head">
              <div>
                <h4 class="job-card-title">${escHtml(j.title)}</h4>
                <div class="job-meta-row">
                  <span>🏢 ${escHtml(j.company)}</span>
                  <span>🌐 ${escHtml(j.portal)}</span>
                  <span>📌 ${escHtml(j.location)} (${escHtml(j.modality)})</span>
                </div>
              </div>
              <span class="job-score-badge">${Number(j.matchScore || 0)}% match</span>
            </div>
            <div class="job-key-pills">
              <span class="job-key-pill salary ${isUnspecifiedSal ? "muted" : ""}">💰 ${escHtml(salaryVal)}</span>
              ${distPill}
              <span class="job-key-pill date" data-tip="${escHtml(dateTip)}">🕒 ${escHtml(ageLabel)}</span>
              ${excBadge}
            </div>
            <p class="job-reason">${escHtml(j.matchReason || "")}</p>
            <div class="job-card-actions">
              ${linkBtn}
              <button type="button" class="secondary-btn job-adapt-btn-sm" data-adapt-job="${origIdx}" data-tip="Genera un CV en PDF ajustado con las palabras clave de esta oferta sin modificar tu CV maestro.">✨ Adaptar PDF</button>
              <button type="button" class="secondary-btn" data-save-crm-job="${origIdx}" data-crm-status="applied" data-tip="Registra esta oferta en Central de Empleos como postulada hoy para hacer seguimiento.">✓ Postulé</button>
              <button type="button" class="secondary-btn" data-save-crm-job="${origIdx}" data-crm-status="queued" data-tip="Guarda la oferta en Cola Domingo para postular el domingo en la tarde y aparecer arriba el lunes.">🕒 Cola Domingo</button>
              <button type="button" class="secondary-btn" data-kit-job="${origIdx}" data-tip="Redacta con IA un mensaje breve de presentación, asunto de correo y respuesta clave para postular.">💬 Kit</button>
            </div>
          </div>`;
      })
      .join("");
    out.innerHTML = noteHtml + cardsHtml;
    out.querySelectorAll("[data-adapt-job]").forEach((btn) => {
      btn.onclick = () => {
        const idx = Number(btn.dataset.adaptJob);
        const job = _lastJobsFound[idx];
        if (job) openJobAdaptModal(job);
      };
    });
    out.querySelectorAll("[data-save-crm-job]").forEach((btn) => {
      btn.onclick = async () => {
        const idx = Number(btn.dataset.saveCrmJob);
        const st = btn.dataset.crmStatus || "applied";
        const job = _lastJobsFound[idx];
        if (!job) return;
        await saveJobToCrm(job, st);
        btn.disabled = true;
        btn.textContent = st === "queued" ? "✓ En Cola" : "✓ Guardado";
      };
    });
    out.querySelectorAll("[data-kit-job]").forEach((btn) => {
      btn.onclick = () => {
        const idx = Number(btn.dataset.kitJob);
        const job = _lastJobsFound[idx];
        if (job) openCareerAiKit(job);
      };
    });
  }

  let _lastAdaptSummaryText = "";
  let _lastAdaptPatch = null;
  let _lastAdaptOfferMeta = { title: "", company: "" };

  function renderAdaptOutput(data) {
    const status = $("#job-adapt-status");
    const out = $("#job-adapt-output");
    const copyBtn = $("#btn-job-adapt-copy");
    const pdfBtn = $("#btn-job-adapt-download-pdf");

    const kws = Array.isArray(data.keywordsToAdd) ? data.keywordsToAdd : [];
    const tips = Array.isArray(data.bulletTips) ? data.bulletTips : [];
    const rewrites = Array.isArray(data.bulletRewrites) ? data.bulletRewrites : [];

    _lastAdaptPatch = {
      tailoredHeadline: data.tailoredHeadline || "",
      tailoredSummary: data.tailoredSummary || "",
      keywordsToAdd: kws,
      bulletRewrites: rewrites,
    };
    _lastAdaptOfferMeta = {
      title: data.offerTitle || _lastAdaptOfferMeta.title || "",
      company: data.offerCompany || _lastAdaptOfferMeta.company || "",
    };

    _lastAdaptSummaryText = [
      data.tailoredHeadline ? `Titular: ${data.tailoredHeadline}` : "",
      data.tailoredSummary ? `\nResumen:\n${data.tailoredSummary}` : "",
      kws.length ? `\nPalabras clave:\n- ${kws.join(", ")}` : "",
      rewrites.length
        ? `\nViñetas optimizadas:\n- ${rewrites.map((r) => r.rewritten).join("\n- ")}`
        : "",
      tips.length ? `\nAjustes sugeridos:\n- ${tips.join("\n- ")}` : "",
    ]
      .filter(Boolean)
      .join("\n");

    if (out) {
      const fullBadge = data.fetchedFullOffer
        ? `<span class="mini-badge">✓ Oferta completa leída desde URL</span>`
        : "";
      const scoreBadge = data.estimatedAtsMatch
        ? `<span class="robot-score-pill">Match ATS est.: ${Number(data.estimatedAtsMatch)}%</span>`
        : "";
      const metaHead = (fullBadge || scoreBadge)
        ? `<div class="btn-row wrap-row" style="margin-bottom:4px;">${scoreBadge}${fullBadge}</div>`
        : "";

      const rewritesHtml = rewrites.length
        ? `<div class="job-adapt-block"><h4>Viñetas optimizadas automáticamente (se aplican al PDF adaptado)</h4>${rewrites
            .map(
              (r) => `
              <div class="bullet-rewrite-card">
                ${r.original ? `<div class="bullet-rewrite-orig">${escHtml(r.original)}</div>` : ""}
                <div class="bullet-rewrite-new">→ ${escHtml(r.rewritten)}</div>
              </div>`
            )
            .join("")}</div>`
        : "";

      out.innerHTML = `
        ${metaHead}
        <div class="job-adapt-block">
          <h4>Titular sugerido</h4>
          <div>${escHtml(data.tailoredHeadline || "—")}</div>
        </div>
        <div class="job-adapt-block">
          <h4>Resumen profesional adaptado</h4>
          <div>${escHtml(data.tailoredSummary || "—")}</div>
        </div>
        ${kws.length ? `<div class="job-adapt-block"><h4>Palabras clave a destacar</h4><div class="kw-chips">${kws.map((k) => `<span class="kw-chip">${escHtml(k)}</span>`).join("")}</div></div>` : ""}
        ${rewritesHtml}
        ${tips.length ? `<div class="job-adapt-block"><h4>Consejos adicionales</h4><ul class="suggest-list">${tips.map((t) => `<li>${escHtml(t)}</li>`).join("")}</ul></div>` : ""}
      `;
    }
    if (status) {
      status.textContent = `Vista previa lista (${data.model || "Multi-IA"}). Tu CV base no fue modificado.`;
    }
    if (copyBtn && _lastAdaptSummaryText) copyBtn.classList.remove("hidden");
    if (pdfBtn) pdfBtn.classList.remove("hidden");
  }

  function openQuickAdaptModal(prefill = {}) {
    const modal = $("#modal-job-adapt");
    const inputBox = $("#job-adapt-input-box");
    const status = $("#job-adapt-status");
    const out = $("#job-adapt-output");
    const copyBtn = $("#btn-job-adapt-copy");
    const pdfBtn = $("#btn-job-adapt-download-pdf");
    if (!modal) return;
    if (inputBox) inputBox.classList.remove("hidden");
    if ($("#inp-adapt-url")) $("#inp-adapt-url").value = prefill.url || "";
    if ($("#inp-adapt-title")) $("#inp-adapt-title").value = prefill.title || "";
    if ($("#inp-adapt-company")) $("#inp-adapt-company").value = prefill.company || "";
    if ($("#inp-adapt-desc")) $("#inp-adapt-desc").value = prefill.description || "";
    if (copyBtn) copyBtn.classList.add("hidden");
    if (pdfBtn) pdfBtn.classList.add("hidden");
    if (status) status.textContent = "Pega la URL o el texto de la oferta y genera tu PDF ATS adaptado en 1 clic.";
    if (out) out.innerHTML = "";
    _lastAdaptSummaryText = "";
    _lastAdaptPatch = null;
    _lastAdaptOfferMeta = { title: prefill.title || "", company: prefill.company || "" };
    modal.classList.remove("hidden");
  }

  async function runFreeOfferAdapt() {
    if (!state.master) return;
    const btn = $("#btn-adapt-generate");
    const status = $("#job-adapt-status");
    const out = $("#job-adapt-output");
    const copyBtn = $("#btn-job-adapt-copy");
    const pdfBtn = $("#btn-job-adapt-download-pdf");
    const url = ($("#inp-adapt-url")?.value || "").trim();
    const title = ($("#inp-adapt-title")?.value || "").trim();
    const company = ($("#inp-adapt-company")?.value || "").trim();
    const description = ($("#inp-adapt-desc")?.value || "").trim();
    if (!url && !title && !description) {
      showToast("Ingresa al menos la URL, cargo o descripción de la oferta.", true);
      return;
    }
    if (btn) btn.disabled = true;
    if (copyBtn) copyBtn.classList.add("hidden");
    if (pdfBtn) pdfBtn.classList.add("hidden");
    if (status) status.textContent = "Analizando oferta y preparando adaptación con Multi-IA…";
    if (out) out.innerHTML = '<div class="suggestions-empty">Generando adaptación no destructiva…</div>';
    _lastAdaptOfferMeta = { title, company };
    try {
      const data = await postJson("/api/offer/adapt", {
        master: state.master,
        presetId: state.master.activePresetId,
        lang: getActiveLang(),
        settings: currentAiSelection(),
        offer: { title, company, url, description },
      });
      renderAdaptOutput(data);
    } catch (err) {
      if (out) out.innerHTML = `<div class="suggestions-empty" style="border-color:var(--ui-red);color:var(--ui-red);">${escHtml(err.message)}</div>`;
      if (status) status.textContent = "";
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function downloadAdaptedAtsPdf() {
    if (!state.master || !_lastAdaptPatch) return;
    const pdfBtn = $("#btn-job-adapt-download-pdf");
    const origText = pdfBtn ? pdfBtn.textContent : "";
    if (pdfBtn) {
      pdfBtn.disabled = true;
      pdfBtn.textContent = "⏳ Generando PDF ATS…";
    }
    try {
      const res = await fetch("/api/offer/adapt-pdf", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          master: state.master,
          presetId: state.master.activePresetId,
          lang: getActiveLang(),
          offerTitle: _lastAdaptOfferMeta.title,
          offerCompany: _lastAdaptOfferMeta.company,
          patch: _lastAdaptPatch,
        }),
      });
      if (!res.ok) {
        let msg = "No se pudo generar el PDF ATS adaptado.";
        try {
          const errJson = await res.json();
          if (errJson.error) msg = errJson.error;
        } catch (e) {}
        throw new Error(msg);
      }
      const blob = await res.blob();
      const cd = res.headers.get("Content-Disposition") || "";
      const fnMatch = cd.match(/filename="([^"]+)"/i);
      const filename = fnMatch ? fnMatch[1] : "CV_ATS_Adaptado.pdf";
      const dlUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = dlUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(dlUrl), 1500);
      showToast(`PDF descargado: <strong>${escHtml(filename)}</strong> (tu CV base sigue intacto).`);
    } catch (err) {
      showToast(escHtml(err.message || "Error al descargar PDF adaptado."), true);
    } finally {
      if (pdfBtn) {
        pdfBtn.disabled = false;
        pdfBtn.textContent = origText || "⬇ Descargar PDF ATS adaptado (1 clic)";
      }
    }
  }

  async function openJobAdaptModal(job) {
    const modal = $("#modal-job-adapt");
    const inputBox = $("#job-adapt-input-box");
    const status = $("#job-adapt-status");
    const out = $("#job-adapt-output");
    const copyBtn = $("#btn-job-adapt-copy");
    const pdfBtn = $("#btn-job-adapt-download-pdf");
    if (!modal) return;
    if (inputBox) inputBox.classList.add("hidden");
    modal.classList.remove("hidden");
    if (copyBtn) copyBtn.classList.add("hidden");
    if (pdfBtn) pdfBtn.classList.add("hidden");
    if (status) status.textContent = `Leyendo oferta completa y generando adaptación para "${job.title}"…`;
    if (out) out.innerHTML = '<div class="suggestions-empty">Preparando propuesta con IA…</div>';
    _lastAdaptSummaryText = "";
    _lastAdaptPatch = null;
    _lastAdaptOfferMeta = { title: job.title || "", company: job.company || "" };

    try {
      const data = await postJson("/api/jobs/adapt-preview", {
        pin: localStorage.getItem(JOBS_PIN_KEY) || "",
        master: state.master,
        presetId: state.master.activePresetId,
        lang: getActiveLang(),
        geminiModel: selectedGeminiModel(),
        settings: currentAiSelection(),
        job,
      });
      renderAdaptOutput(data);
    } catch (err) {
      if (out) out.innerHTML = `<div class="suggestions-empty" style="border-color:var(--ui-red);color:var(--ui-red);">${escHtml(err.message)}</div>`;
      if (status) status.textContent = "";
    }
  }

  function activateDesignSubtab(sub) {
    const target = sub || "templates";
    $$(".design-sub-btn").forEach((b) => {
      const isMatch = b.dataset.subtab === target;
      b.classList.toggle("active", isMatch);
      b.setAttribute("aria-selected", isMatch ? "true" : "false");
    });
    $$(".design-subpane").forEach((p) => p.classList.toggle("active", p.id === `subtab-${target}`));
    if (target === "studio" && !state.aiStatus) {
      fetchAiStatus(false);
    }
  }

  function renderAllEditors() {
    renderTopToolbar();
    renderProfileTab();
    renderSectionsTab();
    renderSkillsTab();
    renderAutoLayoutTab();
    renderTemplateGallery();
    renderAtsTemplateGallery();
    renderPaletteGallery();
    renderFontPicker();
    renderProportionOptions();
    renderDesignSummary();
    renderAiPanel();
    renderThemeControls(themePref());
    renderUiPaletteControls(uiPalettePref());
    updateAiPill();
  }

  /* ========================================================================
     WIRE EVENTS
     ======================================================================== */
  function bindStaticEvents() {
    // Tabs
    $$(".tab-btn").forEach((btn) => {
      btn.onclick = () => {
        $$(".tab-btn").forEach((b) => {
          b.classList.remove("active");
          b.setAttribute("aria-selected", "false");
        });
        $$(".tab-pane").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        btn.setAttribute("aria-selected", "true");
        const pane = $(`#tab-${btn.dataset.tab}`);
        if (pane) pane.classList.add("active");
        if (history && history.replaceState) {
          history.replaceState(null, "", `#${btn.dataset.tab}`);
        }
        if (btn.dataset.tab === "apariencia") {
          renderTemplateGallery();
          renderAtsTemplateGallery();
          renderPaletteGallery();
          renderFontPicker();
          renderProportionOptions();
          renderDesignSummary();
          renderThemeControls(themePref());
          renderUiPaletteControls(uiPalettePref());
          renderAiPanel();
          if (!state.aiStatus) fetchAiStatus(false);
          refreshTranslationState();
        }
      };
    });

    // Sub-tabs dentro de Diseño
    $$(".design-sub-btn").forEach((btn) => {
      btn.onclick = () => activateDesignSubtab(btn.dataset.subtab);
    });

    // Menú compacto ⋯ Más
    const moreBtn = $("#btn-more-menu");
    const morePop = $("#more-menu-popover");
    if (moreBtn && morePop) {
      moreBtn.onclick = (e) => {
        e.stopPropagation();
        const willShow = morePop.classList.contains("hidden");
        morePop.classList.toggle("hidden", !willShow);
        moreBtn.setAttribute("aria-expanded", willShow ? "true" : "false");
      };
      morePop.querySelectorAll(".menu-item-btn").forEach((item) => {
        item.addEventListener("click", () => {
          morePop.classList.add("hidden");
          moreBtn.setAttribute("aria-expanded", "false");
        });
      });
      document.addEventListener("click", (e) => {
        if (!morePop.classList.contains("hidden") && !e.target.closest(".more-menu-wrap")) {
          morePop.classList.add("hidden");
          moreBtn.setAttribute("aria-expanded", "false");
        }
      });
    }

    // Menú sutil Estilos (paletas UI + Día/Noche en la barra superior)
    const stylesBtn = $("#btn-styles-menu");
    const stylesPop = $("#styles-menu-popover");
    if (stylesBtn && stylesPop) {
      stylesBtn.onclick = (e) => {
        e.stopPropagation();
        const willShow = stylesPop.classList.contains("hidden");
        stylesPop.classList.toggle("hidden", !willShow);
        stylesBtn.setAttribute("aria-expanded", willShow ? "true" : "false");
      };
      document.addEventListener("click", (e) => {
        if (!stylesPop.classList.contains("hidden") && !e.target.closest(".styles-menu-wrap")) {
          stylesPop.classList.add("hidden");
          stylesBtn.setAttribute("aria-expanded", "false");
        }
      });
    }

    // Desplegables visuales de tipografía independiente (Visual y ATS) en barra superior
    const fontDropdowns = [
      { btn: $("#btn-font-top"), menu: $("#font-top-menu") },
      { btn: $("#btn-ats-font-top"), menu: $("#ats-font-top-menu") },
    ].filter((d) => d.btn && d.menu);
    fontDropdowns.forEach(({ btn, menu }) => {
      btn.onclick = (e) => {
        e.stopPropagation();
        const willShow = menu.classList.contains("hidden");
        fontDropdowns.forEach((other) => {
          if (other.menu !== menu) {
            other.menu.classList.add("hidden");
            other.btn.setAttribute("aria-expanded", "false");
          }
        });
        menu.classList.toggle("hidden", !willShow);
        btn.setAttribute("aria-expanded", willShow ? "true" : "false");
      };
    });
    if (fontDropdowns.length) {
      document.addEventListener("click", (e) => {
        if (!e.target.closest(".font-top-wrap")) {
          fontDropdowns.forEach(({ btn, menu }) => {
            menu.classList.add("hidden");
            btn.setAttribute("aria-expanded", "false");
          });
        }
      });
    }

    // Preview mode, zoom & Photoshop minimap
    $$("#preview-mode-toggle .seg-btn").forEach((btn) => {
      btn.onclick = () => {
        setPreviewMode(btn.dataset.view);
        refreshLivePreview();
      };
    });
    $("#sel-preview-zoom").onchange = (e) => {
      state.previewZoom = e.target.value;
      applyPreviewZoom();
    };
    let _winStateTimer = null;
    window.addEventListener("resize", () => {
      applyPreviewZoom();
      if (_winStateTimer) clearTimeout(_winStateTimer);
      _winStateTimer = setTimeout(() => {
        fetch("/api/window-state", { method: "POST" }).catch(() => {});
      }, 450);
    });
    const previewStage = $("#preview-stage");
    if (previewStage) {
      previewStage.addEventListener("scroll", () => updateMinimapViewport(), { passive: true });
    }
    const minimapClose = $("#btn-minimap-close");
    const minimapToggle = $("#btn-minimap-toggle");
    const minimapBox = $("#preview-minimap");
    if (minimapClose && minimapToggle && minimapBox) {
      minimapClose.onclick = () => {
        minimapBox.classList.add("hidden");
        minimapToggle.classList.remove("hidden");
      };
      minimapToggle.onclick = () => {
        minimapBox.classList.remove("hidden");
        minimapToggle.classList.add("hidden");
        renderMinimap();
      };
    }
    const minimapVpBtn = $("#btn-minimap-vp-toggle");
    if (minimapVpBtn && minimapBox) {
      const MINIMAP_VP_KEY = "cvstudio.minimapVp";
      const applyMinimapVpState = (isOn) => {
        minimapBox.classList.toggle("vp-hidden", !isOn);
        minimapVpBtn.classList.toggle("active", isOn);
        minimapVpBtn.textContent = isOn ? "ON" : "OFF";
      };
      let savedVp = null;
      try { savedVp = localStorage.getItem(MINIMAP_VP_KEY); } catch (e) {}
      applyMinimapVpState(savedVp === "on");
      minimapVpBtn.onclick = () => {
        const isNowOn = minimapBox.classList.contains("vp-hidden");
        applyMinimapVpState(isNowOn);
        try { localStorage.setItem(MINIMAP_VP_KEY, isNowOn ? "on" : "off"); } catch (e) {}
      };
    }
    const minimapSizeBtn = $("#btn-minimap-size");
    if (minimapSizeBtn && minimapBox) {
      const order = ["sm", "md", "lg"];
      const labels = { sm: "S", md: "M", lg: "L" };
      minimapSizeBtn.onclick = () => {
        const cur = minimapBox.dataset.size || "md";
        const next = order[(order.indexOf(cur) + 1) % order.length];
        minimapBox.dataset.size = next;
        minimapSizeBtn.textContent = labels[next];
        renderMinimap();
      };
    }
    const minimapBody = $("#minimap-body");
    if (minimapBody) {
      minimapBody.onclick = (e) => {
        const stage = $("#preview-stage");
        const canvas = $("#minimap-canvas");
        if (!stage || !canvas) return;
        const rect = canvas.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const rx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
        const ry = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
        const targetLeft = rx * stage.scrollWidth - stage.clientWidth / 2;
        const targetTop = ry * stage.scrollHeight - stage.clientHeight / 2;
        stage.scrollTo({
          left: Math.max(0, targetLeft),
          top: Math.max(0, targetTop),
          behavior: "smooth",
        });
      };
    }

    // Language switch
    $$("[data-lang]").forEach((btn) => {
      btn.onclick = () => {
        commitChange(() => { state.master.activeLanguage = btn.dataset.lang; }, { reRenderEditors: true });
      };
    });

    // Enfoques (Presets)
    $("#preset-select").onchange = (e) => {
      commitChange(() => { state.master.activePresetId = e.target.value; }, { reRenderEditors: true });
    };
    const _enfoqueWizard = {
      mode: "create", // "create" | "restructure"
      step: 1,
      source: "base", // "base" | "upload"
      uploading: false,
      uploadedMaster: null,
      questions: [],
      restructured: null,
    };

    const setEnfoqueWizardStep = (step) => {
      _enfoqueWizard.step = step;
      [1, 2, 3].forEach((n) => {
        const body = $(`#enfoque-step-${n}`);
        const foot = $(`#enfoque-footer-${n}`);
        if (body) body.classList.toggle("hidden", n !== step);
        if (foot) foot.classList.toggle("hidden", n !== step);
      });
      $$("[data-enfoque-step-pill]").forEach((pill) => {
        const n = Number(pill.dataset.enfoqueStepPill);
        pill.classList.toggle("active", n === step);
        pill.classList.toggle("done", n < step);
      });
    };

    const syncEnfoqueSourceUi = () => {
      const src = _enfoqueWizard.source;
      const isUpload = src === "upload";
      const hasFile = Boolean(_enfoqueWizard.uploadedMaster);
      const isBusy = Boolean(_enfoqueWizard.uploading);
      if ($("#card-enfoque-src-base")) $("#card-enfoque-src-base").classList.toggle("selected", !isUpload);
      if ($("#card-enfoque-src-upload")) $("#card-enfoque-src-upload").classList.toggle("selected", isUpload);
      if ($("#enfoque-upload-box")) $("#enfoque-upload-box").classList.toggle("hidden", !isUpload);
      if ($("#enfoque-upload-shared-wrap")) {
        $("#enfoque-upload-shared-wrap").classList.toggle("hidden", !isUpload || !getBaseSharedSections().length);
      }
      if ($("#enfoque-base-options")) $("#enfoque-base-options").classList.toggle("hidden", isUpload || _enfoqueWizard.mode === "restructure");

      const createBtn = $("#btn-create-enfoque");
      const aiBtn = $("#btn-new-enfoque-ai-next");
      const hintEl = $("#enfoque-step-1-hint");
      const step2Pill = document.querySelector('[data-enfoque-step-pill="2"]');

      if (_enfoqueWizard.mode === "restructure") {
        if (aiBtn) {
          aiBtn.textContent = "✨ Preguntas y reestructurar con IA →";
          aiBtn.className = "cta-btn small";
          aiBtn.disabled = false;
        }
        if (hintEl) hintEl.textContent = "Responde 3–5 preguntas para que SenseNova reestructure este enfoque.";
        if (step2Pill) step2Pill.textContent = "2. Preguntas SenseNova IA";
        return;
      }

      if (isUpload) {
        if (createBtn) {
          createBtn.textContent = isBusy ? "Analizando archivo..." : "✓ Cargar CV descifrado";
          createBtn.className = "cta-btn small";
          createBtn.disabled = isBusy || !hasFile;
        }
        if (aiBtn) {
          aiBtn.textContent = "✨ Complementar con preguntas IA →";
          aiBtn.className = "secondary-btn";
          aiBtn.disabled = isBusy || !hasFile;
        }
        if (hintEl) {
          hintEl.textContent = hasFile
            ? "SenseNova ya descifró tu archivo: cárgalo directo o compleméntalo con preguntas."
            : "Selecciona un archivo PDF, Word (.docx) o .json para descifrarlo.";
        }
        if (step2Pill) step2Pill.textContent = "2. Preguntas IA (opcional)";
      } else {
        if (createBtn) {
          createBtn.textContent = "Crear sin IA";
          createBtn.className = "secondary-btn";
          createBtn.disabled = false;
        }
        if (aiBtn) {
          aiBtn.textContent = "✨ Preguntas y reestructurar con IA →";
          aiBtn.className = "cta-btn small";
          aiBtn.disabled = false;
        }
        if (hintEl) hintEl.textContent = "Sin archivo adjunto, SenseNova te hará preguntas breves para reestructurar tu CV actual.";
        if (step2Pill) step2Pill.textContent = "2. Preguntas SenseNova IA";
      }
    };

    const getWizardSourceCv = () => {
      if (_enfoqueWizard.source === "upload" && _enfoqueWizard.uploadedMaster) {
        const um = clone(_enfoqueWizard.uploadedMaster);
        return {
          personal: um.personal || {},
          sections: Array.isArray(um.sections) ? um.sections : [],
          skills: Array.isArray(um.skills) ? um.skills : [],
          layout: um.layout || clone(getEditableLayout()),
        };
      }
      const resolved = resolveClientCv();
      return {
        personal: clone(resolved.personal || {}),
        sections: clone(getEditableSections()),
        skills: clone(getEditableSkills()),
        layout: clone(getEditableLayout()),
      };
    };

    const openNewEnfoqueModal = (opts) => {
      const mode = opts && opts.mode === "restructure" ? "restructure" : "create";
      _enfoqueWizard.mode = mode;
      _enfoqueWizard.source = "base";
      _enfoqueWizard.uploading = false;
      _enfoqueWizard.uploadedMaster = null;
      _enfoqueWizard.questions = [];
      _enfoqueWizard.restructured = null;

      const active = getActivePreset();
      const inp = $("#inp-new-enfoque-name");
      const goal = $("#inp-new-enfoque-goal");
      const titleEl = $("#new-enfoque-modal-title");
      const srcField = $("#enfoque-source-field");
      const createBtn = $("#btn-create-enfoque");
      const fileInp = $("#inp-new-enfoque-file");
      const fileStat = $("#new-enfoque-file-status");
      const filePrev = $("#new-enfoque-file-preview");
      const baseRadio = document.querySelector('input[name="enfoque-source"][value="base"]');
      if (baseRadio) baseRadio.checked = true;
      if (fileInp) fileInp.value = "";
      if (fileStat) fileStat.textContent = "Ningún archivo cargado todavía.";
      if (filePrev) {
        filePrev.innerHTML = "";
        filePrev.classList.add("hidden");
      }
      if (goal) goal.value = "";
      if ($("#chk-new-enfoque-independent")) $("#chk-new-enfoque-independent").checked = true;

      if (mode === "restructure" && active) {
        if (titleEl) titleEl.textContent = `✨ Reestructurar "${active.name}" con SenseNova IA`;
        if (inp) inp.value = active.name || "";
        if (srcField) srcField.classList.add("hidden");
        if (createBtn) createBtn.classList.add("hidden");
      } else {
        if (titleEl) titleEl.textContent = "🎯 Nuevo Enfoque de Currículum";
        if (inp) inp.value = "";
        if (srcField) srcField.classList.remove("hidden");
        if (createBtn) createBtn.classList.remove("hidden");
      }

      setEnfoqueWizardStep(1);
      syncEnfoqueSourceUi();
      const modal = $("#modal-new-enfoque");
      if (modal) {
        modal.classList.remove("hidden");
        if (inp) setTimeout(() => inp.focus(), 40);
      }
    };
    window.__openEnfoqueRestructureWizard = () => openNewEnfoqueModal({ mode: "restructure" });
    $("#btn-new-preset").onclick = () => openNewEnfoqueModal({ mode: "create" });

    $$('input[name="enfoque-source"]').forEach((rad) => {
      rad.addEventListener("change", () => {
        _enfoqueWizard.source = rad.value === "upload" ? "upload" : "base";
        syncEnfoqueSourceUi();
      });
    });

    const renderParsedFilePreview = (masterObj) => {
      const p = (masterObj && masterObj.personal) || {};
      const secs = Array.isArray(masterObj && masterObj.sections) ? masterObj.sections : [];
      const sks = Array.isArray(masterObj && masterObj.skills) ? masterObj.skills : [];
      const itemCount = secs.reduce((acc, s) => acc + ((s.items || []).length), 0);
      const secNames = secs.map((s) => s.title || s.type).filter(Boolean).slice(0, 6);
      const summaryExcerpt = String(p.summary || "").trim();
      const shortSum = summaryExcerpt.length > 180 ? `${summaryExcerpt.slice(0, 180)}…` : summaryExcerpt;
      return `
        <div><strong>Nombre descifrado:</strong> ${escHtml(p.fullName || "—")}</div>
        <div><strong>Titular descifrado:</strong> ${escHtml(p.headline || "—")}</div>
        ${shortSum ? `<div class="muted-small"><strong>Resumen:</strong> ${escHtml(shortSum)}</div>` : ""}
        <div><strong>Secciones (${secs.length}):</strong> ${escHtml(secNames.join(" · ") || "—")} (${itemCount} registros · ${sks.length} habilidades)</div>
        <div class="muted-small" style="margin-top:4px;">Pulsa <strong>«✓ Cargar CV descifrado»</strong> para usarlo tal cual, o <strong>«✨ Complementar con preguntas IA →»</strong> si deseas que SenseNova lo ajuste aún más.</div>`;
    };

    if ($("#btn-new-enfoque-pick-file") && $("#inp-new-enfoque-file")) {
      $("#btn-new-enfoque-pick-file").onclick = () => $("#inp-new-enfoque-file").click();
      $("#inp-new-enfoque-file").onchange = async (ev) => {
        const file = ev.target.files && ev.target.files[0];
        if (!file) return;
        const stat = $("#new-enfoque-file-status");
        const prev = $("#new-enfoque-file-preview");
        _enfoqueWizard.uploadedMaster = null;
        _enfoqueWizard.uploading = true;
        syncEnfoqueSourceUi();

        if (file.name.toLowerCase().endsWith(".json")) {
          try {
            const raw = await file.text();
            const parsed = JSON.parse(raw.replace(/^\uFEFF/, ""));
            if (!parsed || typeof parsed !== "object" || !parsed.personal || !Array.isArray(parsed.sections)) {
              throw new Error("El archivo JSON no tiene estructura válida de CV Studio (personal y sections).");
            }
            _enfoqueWizard.uploadedMaster = parsed;
            if (stat) stat.textContent = `Plantilla JSON "${file.name}" lista.`;
            if (prev) {
              prev.classList.remove("hidden");
              prev.innerHTML = renderParsedFilePreview(parsed);
            }
          } catch (err) {
            if (stat) stat.textContent = "Error al leer JSON.";
            if (prev) {
              prev.classList.remove("hidden");
              prev.innerHTML = `<span class="muted-small" style="color:var(--ui-red);">${escHtml(err.message)}</span>`;
            }
            showToast(escHtml(err.message), true);
          } finally {
            _enfoqueWizard.uploading = false;
            syncEnfoqueSourceUi();
          }
          return;
        }

        if (stat) stat.textContent = `Analizando "${file.name}" con SenseNova...`;
        if (prev) {
          prev.classList.remove("hidden");
          prev.innerHTML = `<span class="muted-small">Extrayendo texto y descifrando tu currículum con SenseNova...</span>`;
        }
        const fd = new FormData();
        fd.append("file", file);
        fd.append("settings", JSON.stringify(currentAiSelection()));
        try {
          const res = await fetch("/api/import/document", { method: "POST", body: fd });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || "No se pudo interpretar el currículum.");
          _enfoqueWizard.uploadedMaster = data.master;
          if (stat) stat.textContent = `Descifrado con ${data.model || "SenseNova"} (${data.rawChars || 0} caracteres).`;
          if (prev) {
            prev.innerHTML = renderParsedFilePreview(data.master);
          }
          fetchAiStatus(false);
        } catch (err) {
          if (stat) stat.textContent = "Error al analizar documento.";
          if (prev) prev.innerHTML = `<span class="muted-small" style="color:var(--ui-red);">${escHtml(err.message)}</span>`;
          showToast(escHtml(err.message), true);
        } finally {
          _enfoqueWizard.uploading = false;
          syncEnfoqueSourceUi();
        }
      };
    }

    const validateEnfoqueStep1 = () => {
      const inp = $("#inp-new-enfoque-name");
      const name = inp ? inp.value.trim() : "";
      if (!name) {
        if (inp) inp.focus();
        showToast("Escribe un nombre para el enfoque.", true);
        return null;
      }
      if (_enfoqueWizard.uploading) {
        showToast("Espera un momento a que SenseNova termine de descifrar el archivo.", true);
        return null;
      }
      if (_enfoqueWizard.source === "upload" && !_enfoqueWizard.uploadedMaster) {
        showToast("Selecciona primero un archivo PDF, Word (.docx) o .json válido.", true);
        return null;
      }
      return name;
    };

    const namespaceUploadedEntities = (sections, skills, prefix) => {
      const normSecs = clone(sections || []).map((sec, sIdx) => {
        const sid = `${prefix}-sec-${sIdx + 1}`;
        const items = (sec.items || []).map((it, iIdx) => ({
          ...it,
          id: `${sid}-it-${iIdx + 1}`,
        }));
        return { ...sec, id: sid, items };
      });
      const normSkills = clone(skills || []).map((sk, kIdx) => ({
        ...sk,
        id: `${prefix}-sk-${kIdx + 1}`,
      }));
      return { sections: normSecs, skills: normSkills };
    };

    const buildPresetOverridesFromCv = (srcCv, { independent, uniquePrefix = "", useBaseShared = false }) => {
      if (!independent) {
        const active = getActivePreset();
        return clone(active ? active.overrides : { headline: null, summary: null, layout: {} });
      }
      const p = srcCv.personal || {};
      let secs = clone(srcCv.sections || []);
      let sks = clone(srcCv.skills || []);
      if (useBaseShared) {
        const baseShared = getBaseSharedSections();
        secs = secs.filter((s) => {
          if (!s) return false;
          if (baseShared.some((b) => b.id === s.id)) return false;
          const sType = String(s.type || "").toLowerCase();
          const sTitle = String(s.title || "").trim().toLowerCase();
          return !baseShared.some((b) => {
            const bType = String(b.type || "").toLowerCase();
            if (bType && bType !== "custom") return bType === sType;
            return String(b.title || "").trim().toLowerCase() === sTitle;
          });
        });
      }
      if (uniquePrefix) {
        const ns = namespaceUploadedEntities(secs, sks, uniquePrefix);
        secs = ns.sections;
        sks = ns.skills;
      }
      return {
        independent: true,
        headline: p.headline || null,
        summary: p.summary || null,
        personal: { headline: p.headline || "", summary: p.summary || "" },
        sections: secs,
        skills: sks,
        layout: clone(srcCv.layout || {}),
        excludedSharedSections: [],
        sectionOrder: null,
        disabledSections: [],
        disabledItems: [],
        visualSkills: null,
        atsSkills: null,
      };
    };

    const fillEmptyMasterContacts = (srcPersonal) => {
      if (!srcPersonal || !state.master) return;
      if (!state.master.personal) state.master.personal = {};
      SHARED_CONTACT_FIELDS.forEach((k) => {
        if (!state.master.personal[k] && srcPersonal[k]) {
          state.master.personal[k] = srcPersonal[k];
        }
      });
    };

    if ($("#btn-create-enfoque")) {
      const submitNewEnfoque = () => {
        const name = validateEnfoqueStep1();
        if (!name) return;
        const fromUpload = _enfoqueWizard.source === "upload";
        const makeIndependent = fromUpload || Boolean($("#chk-new-enfoque-independent") && $("#chk-new-enfoque-independent").checked);
        const useBaseShared = Boolean($("#chk-enfoque-use-base-shared") ? $("#chk-enfoque-use-base-shared").checked : true);
        const srcCv = getWizardSourceCv();
        const presetId = `preset-${Date.now().toString(36)}`;
        const newPreset = {
          id: presetId,
          name,
          description: fromUpload ? "Enfoque cargado desde documento" : "Enfoque personalizado",
          overrides: buildPresetOverridesFromCv(srcCv, {
            independent: makeIndependent,
            uniquePrefix: makeIndependent ? presetId : "",
            useBaseShared: makeIndependent && useBaseShared,
          }),
        };
        commitChange(() => {
          if (fromUpload) fillEmptyMasterContacts(srcCv.personal);
          state.master.presets.push(newPreset);
          state.master.activePresetId = newPreset.id;
        }, { reRenderEditors: true });
        const modal = $("#modal-new-enfoque");
        if (modal) modal.classList.add("hidden");
        showToast(
          fromUpload
            ? `Enfoque <strong>${escHtml(name)}</strong> creado con el CV descifrado.`
            : `Enfoque <strong>${escHtml(name)}</strong> creado${makeIndependent ? " (independiente)" : ""}.`
        );
      };
      $("#btn-create-enfoque").onclick = submitNewEnfoque;
    }

    if ($("#btn-new-enfoque-ai-next")) {
      $("#btn-new-enfoque-ai-next").onclick = async () => {
        const name = validateEnfoqueStep1();
        if (!name) return;
        const btn = $("#btn-new-enfoque-ai-next");
        const qBox = $("#enfoque-ai-questions");
        const qStat = $("#enfoque-ai-q-status");
        const goal = ($("#inp-new-enfoque-goal") && $("#inp-new-enfoque-goal").value.trim()) || "";
        btn.disabled = true;
        setEnfoqueWizardStep(2);
        if (qStat) qStat.textContent = `SenseNova está analizando tu CV para preparar preguntas sobre «${name}»...`;
        if (qBox) qBox.innerHTML = '<div class="suggestions-empty">Generando preguntas con SenseNova IA...</div>';
        try {
          const data = await postJson("/api/enfoques/ai-questions", {
            cv: getWizardSourceCv(),
            enfoqueName: name,
            targetGoal: goal,
            ...currentAiSelection(),
          });
          _enfoqueWizard.questions = Array.isArray(data.questions) ? data.questions : [];
          if (qStat) {
            qStat.textContent = `Responde lo que consideres clave (${data.model || "SenseNova"} · ${data.elapsedSec || 0} s) para reestructurar tu CV hacia «${name}»:`;
          }
          if (qBox) {
            qBox.innerHTML = _enfoqueWizard.questions
              .map((q, idx) => {
                const chips = (q.quickOptions || [])
                  .map((opt) => `<button type="button" class="rec-chip" data-enfoque-q="${idx}" data-chip-val="${escHtml(opt)}">${escHtml(opt)}</button>`)
                  .join("");
                return `
                  <div class="rec-q-card">
                    <div class="rec-q-title">${idx + 1}. ${escHtml(q.question)}</div>
                    ${q.why ? `<div class="rec-q-why">${escHtml(q.why)}</div>` : ""}
                    ${chips ? `<div class="rec-chips-row">${chips}</div>` : ""}
                    <textarea class="rec-q-input" data-enfoque-ans="${idx}" rows="2" placeholder="${escHtml(q.placeholder || "Tu respuesta...")}"></textarea>
                  </div>`;
              })
              .join("");
            qBox.querySelectorAll("[data-enfoque-q]").forEach((chip) => {
              chip.onclick = () => {
                const idx = chip.dataset.enfoqueQ;
                const ta = qBox.querySelector(`[data-enfoque-ans="${idx}"]`);
                if (!ta) return;
                const val = chip.dataset.chipVal || "";
                const cur = ta.value.trim();
                ta.value = cur ? `${cur}; ${val}` : val;
                ta.focus();
              };
            });
          }
          fetchAiStatus(false);
        } catch (err) {
          if (qStat) qStat.textContent = "No se pudieron generar las preguntas.";
          if (qBox) qBox.innerHTML = `<div class="suggestions-empty" style="border-color:var(--ui-red);color:var(--ui-red);">${escHtml(err.message)}</div>`;
          showToast(escHtml(err.message), true);
        } finally {
          btn.disabled = false;
        }
      };
    }

    if ($("#btn-enfoque-back-1")) {
      $("#btn-enfoque-back-1").onclick = () => setEnfoqueWizardStep(1);
    }
    if ($("#btn-enfoque-back-2")) {
      $("#btn-enfoque-back-2").onclick = () => setEnfoqueWizardStep(2);
    }

    if ($("#btn-enfoque-ai-generate")) {
      $("#btn-enfoque-ai-generate").onclick = async () => {
        const name = ($("#inp-new-enfoque-name") && $("#inp-new-enfoque-name").value.trim()) || "Enfoque";
        const goal = ($("#inp-new-enfoque-goal") && $("#inp-new-enfoque-goal").value.trim()) || "";
        const answers = _enfoqueWizard.questions.map((q, idx) => {
          const ta = document.querySelector(`[data-enfoque-ans="${idx}"]`);
          return { question: q.question, answer: ta ? ta.value.trim() : "" };
        });
        const btn = $("#btn-enfoque-ai-generate");
        const prevStat = $("#enfoque-ai-prev-status");
        const prevBox = $("#enfoque-ai-preview");
        const applyBtn = $("#btn-enfoque-ai-apply");
        btn.disabled = true;
        if (applyBtn) applyBtn.disabled = true;
        setEnfoqueWizardStep(3);
        if (prevStat) prevStat.textContent = `Reestructurando currículum para «${name}» con SenseNova IA...`;
        if (prevBox) prevBox.innerHTML = '<div class="suggestions-empty">Reordenando secciones, adaptando logros y eligiendo plantilla/paleta...</div>';

        try {
          const data = await postJson("/api/enfoques/ai-restructure", {
            cv: getWizardSourceCv(),
            enfoqueName: name,
            targetGoal: goal,
            answers,
            ...currentAiSelection(),
          });
          const r = data.restructured || {};
          _enfoqueWizard.restructured = r;
          const CVR = window.CVRenderer;
          const lay = r.layout || {};
          const tplObj = CVR && CVR.TEMPLATES.find((t) => t.id === lay.template);
          const atsObj = CVR && CVR.ATS_TEMPLATES.find((t) => t.id === lay.atsTemplate);
          const palObj = CVR && CVR.PALETTES.find((p) => p.id === lay.palette);
          const activeSecs = (r.sections || []).filter((s) => s.enabled !== false);
          const activeVisSkills = (r.skills || []).filter((s) => s.enabled !== false && s.showInVisual !== false).slice(0, 12);
          const changesHtml = (r.changesSummary || []).map((c) => `<li>${escHtml(c)}</li>`).join("");
          const secsHtml = activeSecs
            .map((s) => {
              const itemsOn = (s.items || []).filter((it) => it.enabled !== false).length;
              return `<li><strong>${escHtml(s.title)}</strong> (${itemsOn} ítem(s) activos)</li>`;
            })
            .join("");

          if (prevStat) {
            prevStat.textContent = `Propuesta lista (${data.model || "SenseNova"} · ${data.elapsedSec || 0} s). Tu CV base y otros enfoques no se modificarán.`;
          }
          if (prevBox) {
            prevBox.innerHTML = `
              <div class="enfoque-preview-card">
                <h4>Titular y Resumen propuestos</h4>
                <div><strong>${escHtml((r.personal && r.personal.headline) || "—")}</strong></div>
                <div class="muted-small" style="white-space:pre-line;">${escHtml((r.personal && r.personal.summary) || "—")}</div>
              </div>
              <div class="enfoque-preview-card">
                <h4>Diseño y formato sugerido</h4>
                <div>Visual: <strong>${escHtml(tplObj ? tplObj.name : lay.template || "auto")}</strong> · ATS: <strong>${escHtml(atsObj ? atsObj.name : lay.atsTemplate || "ats_classic")}</strong> · Paleta: <strong>${escHtml(palObj ? palObj.name : lay.palette || "steel_cyan")}</strong></div>
                ${r.rationale ? `<div class="muted-small">${escHtml(r.rationale)}</div>` : ""}
              </div>
              <div class="enfoque-preview-card">
                <h4>Estructura y cambios aplicados</h4>
                ${changesHtml ? `<ul class="suggest-list">${changesHtml}</ul>` : ""}
                <div class="muted-small" style="margin-top:4px;"><strong>Orden de secciones activas:</strong></div>
                <ol class="suggest-list">${secsHtml}</ol>
                ${activeVisSkills.length ? `<div class="kw-chips" style="margin-top:6px;">${activeVisSkills.map((sk) => `<span class="kw-chip">${escHtml(sk.name)}</span>`).join("")}</div>` : ""}
              </div>`;
          }
          if (applyBtn) applyBtn.disabled = false;
          fetchAiStatus(false);
        } catch (err) {
          if (prevStat) prevStat.textContent = "Error al generar la reestructuración.";
          if (prevBox) prevBox.innerHTML = `<div class="suggestions-empty" style="border-color:var(--ui-red);color:var(--ui-red);">${escHtml(err.message)}</div>`;
          showToast(escHtml(err.message), true);
        } finally {
          btn.disabled = false;
        }
      };
    }

    if ($("#btn-enfoque-ai-apply")) {
      $("#btn-enfoque-ai-apply").onclick = () => {
        const r = _enfoqueWizard.restructured;
        if (!r) return;
        const name = ($("#inp-new-enfoque-name") && $("#inp-new-enfoque-name").value.trim()) || "Enfoque IA";
        const fromUpload = _enfoqueWizard.source === "upload";
        const useBaseShared = Boolean($("#chk-enfoque-use-base-shared") ? $("#chk-enfoque-use-base-shared").checked : true);

        if (_enfoqueWizard.mode === "restructure") {
          const active = getActivePreset();
          if (!active) return;
          const overrides = buildPresetOverridesFromCv(r, {
            independent: true,
            uniquePrefix: active.id,
            useBaseShared: false,
          });
          commitChange(() => {
            active.name = name;
            active.overrides = overrides;
          }, { reRenderEditors: true, backupLabel: "ai_restructure_enfoque" });
          showToast(`Enfoque <strong>${escHtml(name)}</strong> reestructurado con SenseNova IA.`);
        } else {
          const presetId = `preset-${Date.now().toString(36)}`;
          const overrides = buildPresetOverridesFromCv(r, {
            independent: true,
            uniquePrefix: presetId,
            useBaseShared,
          });
          const newPreset = {
            id: presetId,
            name,
            description: "Enfoque reestructurado con SenseNova IA",
            overrides,
          };
          commitChange(() => {
            if (fromUpload) fillEmptyMasterContacts(r.personal);
            state.master.presets.push(newPreset);
            state.master.activePresetId = newPreset.id;
          }, { reRenderEditors: true, backupLabel: "ai_new_enfoque" });
          showToast(`Enfoque independiente <strong>${escHtml(name)}</strong> creado con SenseNova IA.`);
        }
        const modal = $("#modal-new-enfoque");
        if (modal) modal.classList.add("hidden");
      };
    }

    if ($("#btn-shared-conflict-confirm")) {
      $("#btn-shared-conflict-confirm").onclick = () => {
        if (!_pendingSharedConflict) return;
        const checked = document.querySelector('input[name="shared-conflict-choice"]:checked');
        const choice = (checked && checked.value) || "replace";
        const { secId, conflicts } = _pendingSharedConflict;
        _pendingSharedConflict = null;
        const modal = $("#modal-shared-section-conflict");
        if (modal) modal.classList.add("hidden");
        applySharedSectionChoice(secId, conflicts, choice);
      };
    }
    const openRenameEnfoqueModal = () => {
      const active = getActivePreset();
      if (!active) return;
      const inp = $("#inp-rename-enfoque-name");
      if (inp) inp.value = active.name || "";
      const modal = $("#modal-rename-enfoque");
      if (modal) {
        modal.classList.remove("hidden");
        if (inp) setTimeout(() => { inp.focus(); inp.select(); }, 40);
      }
    };
    if ($("#btn-rename-preset")) {
      $("#btn-rename-preset").onclick = openRenameEnfoqueModal;
    }
    if ($("#btn-save-enfoque-name")) {
      const submitRenameEnfoque = () => {
        const active = getActivePreset();
        const inp = $("#inp-rename-enfoque-name");
        const modal = $("#modal-rename-enfoque");
        const name = inp ? inp.value.trim() : "";
        if (!active || !name) {
          if (inp) inp.focus();
          return;
        }
        if (name !== active.name) {
          commitChange(() => {
            active.name = name;
          }, { reRenderEditors: true });
          showToast(`Enfoque renombrado a <strong>${escHtml(name)}</strong>.`);
        }
        if (modal) modal.classList.add("hidden");
      };
      $("#btn-save-enfoque-name").onclick = submitRenameEnfoque;
      if ($("#inp-rename-enfoque-name")) {
        $("#inp-rename-enfoque-name").addEventListener("keydown", (ev) => {
          if (ev.key === "Enter") {
            ev.preventDefault();
            submitRenameEnfoque();
          }
        });
      }
    }
    $("#btn-del-preset").onclick = () => {
      const active = getActivePreset();
      if (!active || active.id === "preset-integral") return;
      if (!confirm(`¿Eliminar el enfoque "${active.name}"?`)) return;
      commitChange(() => {
        state.master.presets = state.master.presets.filter((p) => p.id !== active.id);
        state.master.activePresetId = state.master.presets[0].id;
      }, { reRenderEditors: true, backupLabel: "delete_preset" });
    };

    // Undo shortcut
    $("#btn-undo").onclick = undoLast;
    window.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) {
        e.preventDefault();
        undoLast();
      }
    });

    // Personal inputs
    [
      ["#inp-fullName", "fullName"],
      ["#inp-headline", "headline"],
      ["#inp-phone", "phone"],
      ["#inp-email", "email"],
      ["#inp-location", "location"],
      ["#inp-website", "website"],
      ["#inp-linkedin", "linkedin"],
      ["#inp-summary", "summary"],
    ].forEach(([sel, field]) => {
      $(sel).oninput = (e) => {
        if (field === "summary") {
          $("#summary-counter").textContent = `${e.target.value.length} caracteres`;
        }
        if (field === "linkedin") {
          const low = e.target.value.toLowerCase();
          $("#linkedin-warn").classList.toggle("hidden", !["shorturl.at", "bit.ly", "tinyurl.com", "t.co/"].some((s) => low.includes(s)));
        }
        commitChange(() => setPersonalFieldValue(field, e.target.value), {
          debouncePreview: true,
          undoGroup: `personal:${field}`,
        });
      };
    });

    // Photo controls
    $("#chk-photo-enabled").onchange = (e) => {
      commitChange(() => { state.master.photo.enabled = e.target.checked; });
      refreshCroppedPhoto();
    };
    $("#sel-photo-shape").onchange = (e) => {
      commitChange(() => { state.master.photo.shape = e.target.value; });
    };
    [
      ["#rng-photo-zoom", "zoom", "#val-photo-zoom", (v) => `${Number(v).toFixed(2)}x`],
      ["#rng-photo-x", "offsetX", "#val-photo-x", (v) => String(v)],
      ["#rng-photo-y", "offsetY", "#val-photo-y", (v) => String(v)],
    ].forEach(([sel, key, lblSel, fmt]) => {
      $(sel).oninput = (e) => {
        const val = Number(e.target.value);
        $(lblSel).textContent = fmt(val);
        state.master.photo[key] = val;
        clearTimeout(state.photoTimer);
        state.photoTimer = setTimeout(async () => {
          await refreshCroppedPhoto();
          scheduleSave(false);
        }, 120);
      };
    });
    $("#inp-photo-file").onchange = async (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const fd = new FormData();
      fd.append("photo", file);
      try {
        const res = await fetch("/api/photo", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Error subiendo foto");
        state.photoInfo = data.photoInfo;
        state.photoDataUri = data.photoDataUri;
        state.master.photo.enabled = true;
        state.master.photo.filename = data.photoInfo.filename;
        renderProfileTab();
        refreshLivePreview();
        showToast("Fotografía actualizada correctamente.");
      } catch (err) {
        showToast(escHtml(err.message), true);
      }
      e.target.value = "";
    };

    // QR controls
    $("#chk-qr-enabled").onchange = (e) => {
      commitChange(() => { state.master.qr.enabled = e.target.checked; });
    };
    $("#inp-qr-url").oninput = (e) => {
      const url = e.target.value;
      commitChange(() => { state.master.qr.url = url; });
      clearTimeout(state.qrTimer);
      state.qrTimer = setTimeout(() => refreshQrSvg(url), 180);
    };
    $("#inp-qr-label").oninput = (e) => {
      const val = e.target.value;
      commitChange(() => {
        if (getActiveLang() === "en") {
          ensureEnNode().qrLabel = val;
        } else {
          state.master.qr.label = val;
        }
      });
    };
    $("#btn-qr-use-linkedin").onclick = () => {
      const url = state.master.personal.linkedin || "";
      $("#inp-qr-url").value = url;
      commitChange(() => { state.master.qr.url = url; });
      refreshQrSvg(url);
    };

    // Add Section & Skill
    $("#btn-add-section").onclick = () => {
      const type = $("#sel-new-section-type").value;
      const defaults = {
        experience: { title: "Nueva Experiencia", ats: "Experiencia Adicional", zone: "main" },
        projects: { title: "Proyectos Destacados", ats: "Proyectos", zone: "main" },
        education: { title: "Formación Complementaria", ats: "Educación", zone: "main" },
        certifications: { title: "Certificaciones y Cursos", ats: "Certificaciones", zone: "flexible" },
        achievements: { title: "Logros y Reconocimientos", ats: "Logros Destacados", zone: "main" },
        custom: { title: "Nueva Sección", ats: "Información Adicional", zone: "flexible" },
      };
      const cfg = defaults[type] || defaults.custom;
      const newSecId = uid("sec");
      const newItemId = uid("item");
      state.pendingFocusTarget = { secId: newSecId, itemId: newItemId };
      commitChange(() => {
        getEditableSections().push({
          id: newSecId,
          type,
          title: cfg.title,
          atsTitle: cfg.ats,
          zoneAffinity: cfg.zone,
          enabled: true,
          items: [
            {
              id: newItemId,
              enabled: true,
              title: "Primer registro",
              subtitle: type === "education" ? "Institución / Casa de Estudios" : "Institución / Contexto",
              dates: "2026",
              location: "",
              url: "",
              tags: [],
              bullets: type === "education" || type === "certifications" ? [] : ["Detalle relevante de impacto o resultado."],
            },
          ],
        });
      }, { reRenderEditors: true });
    };

    $("#btn-add-skill").onclick = () => {
      commitChange(() => {
        getEditableSkills().push({
          id: uid("sk"),
          name: "Nueva Habilidad",
          atsName: "Nueva Habilidad",
          category: "CAD y Manufactura",
          group: "technical",
          level: 85,
          levelLabel: "Avanzado",
          showInVisual: true,
          showInAts: true,
          enabled: true,
        });
      }, { reRenderEditors: true });
    };

    // Auto-Layout controls
    [
      ["#sel-layout-mode", "mode"],
      ["#sel-layout-pageTarget", "pageTarget"],
      ["#sel-layout-page2Style", "page2Style"],
      ["#sel-layout-skillStyle", "skillStyle"],
      ["#sel-layout-density", "density"],
      ["#sel-layout-eduCols", "educationColumns"],
      ["#sel-layout-paper", "paperSize"],
    ].forEach(([sel, key]) => {
      $(sel).onchange = (e) => {
        let v = e.target.value;
        if (key === "educationColumns" && v !== "auto") v = Number(v);
        commitChange(() => { setEditableLayoutField(key, v); });
      };
    });
    $("#chk-layout-migration").onchange = (e) => commitChange(() => { setEditableLayoutField("allowZoneMigration", e.target.checked); });
    $("#chk-layout-openAfter").onchange = (e) => commitChange(() => { setEditableLayoutField("openAfterExport", e.target.checked); });

    // Tema claro / oscuro
    $("#btn-theme").onclick = cycleTheme;
    $$("#theme-options .seg-btn").forEach((btn) => {
      btn.onclick = () => applyTheme(btn.dataset.themeChoice);
    });
    if (window.matchMedia) {
      const mq = window.matchMedia("(prefers-color-scheme: light)");
      const onSchemeChange = () => {
        if (themePref() === "auto") applyTheme("auto", { silentSave: true });
      };
      if (mq.addEventListener) mq.addEventListener("change", onSchemeChange);
      else if (mq.addListener) mq.addListener(onSchemeChange);
    }
    window.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "t") {
        e.preventDefault();
        cycleTheme();
      }
    });

    // Vista previa
    $("#btn-preview-refresh").onclick = () => {
      refreshLivePreview();
    };

    // IA (SenseNova + fallback): selector rápido en ⋯ Más y modal dedicado
    const openAiSettingsModal = () => {
      renderAiPanel();
      if (!state.aiStatus) fetchAiStatus(false);
      refreshTranslationState();
      const modal = $("#modal-ai-settings");
      if (modal) modal.classList.remove("hidden");
    };
    if ($("#btn-open-ai-modal")) $("#btn-open-ai-modal").onclick = openAiSettingsModal;
    $("#ai-pill").onclick = (e) => {
      if (e.target && e.target.closest("select, button")) return;
      openAiSettingsModal();
    };
    const btnRefreshTop = $("#btn-ai-refresh-top");
    if (btnRefreshTop) btnRefreshTop.onclick = () => fetchAiStatus(true);
    $("#btn-ai-refresh").onclick = () => fetchAiStatus(true);
    $("#btn-ai-test").onclick = testAiConnection;
    $("#btn-ai-save").onclick = async () => {
      scheduleSave(true);
      showToast("Ajustes de IA guardados.");
      await fetchAiStatus(true);
    };
    $("#sel-ai-provider").onchange = (e) => {
      const ai = aiSettings();
      ai.providerId = e.target.value;
      const prov = providerById(ai.providerId);
      ai.model = prov && prov.models && prov.models[0] ? prov.models[0].id : "";
      scheduleSave(false);
      renderAiPanel();
      updateAiPill();
      refreshTranslationState();
    };
    const syncModelChange = (val) => {
      aiSettings().model = val;
      if ($("#sel-ai-model")) $("#sel-ai-model").value = val;
      if ($("#sel-ai-model-top")) $("#sel-ai-model-top").value = val;
      scheduleSave(false);
      updateAiPill();
      refreshTranslationState();
    };
    $("#sel-ai-model").onchange = (e) => syncModelChange(e.target.value);
    if ($("#sel-ai-model-top")) {
      $("#sel-ai-model-top").onchange = (e) => syncModelChange(e.target.value);
    }
    $("#inp-ai-endpoint").onchange = (e) => {
      const ai = aiSettings();
      const pid = ai.providerId || "sensenova";
      if (!ai.endpoints) ai.endpoints = {};
      ai.endpoints[pid] = e.target.value.trim();
      scheduleSave(false);
    };
    $("#inp-ai-timeout").onchange = (e) => {
      const v = Math.max(20, Math.min(600, Number(e.target.value) || 120));
      aiSettings().timeoutSec = v;
      e.target.value = v;
      scheduleSave(false);
    };
    $("#inp-ai-temp").onchange = (e) => {
      const v = Math.max(0, Math.min(1, Number(e.target.value) || 0.2));
      aiSettings().temperature = v;
      e.target.value = v;
      scheduleSave(false);
    };

    // IA: traducir y sugerencias
    if ($("#btn-translate")) $("#btn-translate").onclick = openTranslateModal;
    if ($("#btn-lang-translate-cta")) $("#btn-lang-translate-cta").onclick = openTranslateModal;
    $("#btn-translate-run").onclick = () =>
      startTranslation((state.translateCtx && state.translateCtx.mode) || "pending");
    $("#btn-translate-all").onclick = () => startTranslation("all");
    if ($("#btn-ai-translate-tab")) $("#btn-ai-translate-tab").onclick = openTranslateModal;

    // Botón Análisis (desplegable con 2 opciones: Análisis de CV / Mapeo laboral Chile)
    const analysisBtn = $("#btn-suggestions");
    const analysisPop = $("#analysis-menu-popover");
    if (analysisBtn && analysisPop) {
      analysisBtn.onclick = (e) => {
        e.stopPropagation();
        const willShow = analysisPop.classList.contains("hidden");
        analysisPop.classList.toggle("hidden", !willShow);
        analysisBtn.setAttribute("aria-expanded", willShow ? "true" : "false");
      };
      document.addEventListener("click", (e) => {
        if (!analysisPop.classList.contains("hidden") && !e.target.closest(".analysis-menu-wrap")) {
          analysisPop.classList.add("hidden");
          analysisBtn.setAttribute("aria-expanded", "false");
        }
      });
    } else if (analysisBtn) {
      analysisBtn.onclick = openSuggestionsModal;
    }
    if ($("#btn-open-cv-analysis")) {
      $("#btn-open-cv-analysis").onclick = () => {
        if (analysisPop) analysisPop.classList.add("hidden");
        if (analysisBtn) analysisBtn.setAttribute("aria-expanded", "false");
        openSuggestionsModal();
      };
    }
    if ($("#btn-open-rec-letter")) {
      $("#btn-open-rec-letter").onclick = () => {
        if (analysisPop) analysisPop.classList.add("hidden");
        if (analysisBtn) analysisBtn.setAttribute("aria-expanded", "false");
        openRecLetterModal();
      };
    }
    if ($("#btn-open-job-search")) {
      $("#btn-open-job-search").onclick = () => {
        if (analysisPop) analysisPop.classList.add("hidden");
        if (analysisBtn) analysisBtn.setAttribute("aria-expanded", "false");
        openJobSearchModal();
      };
    }
    if ($("#btn-open-quick-adapt")) {
      $("#btn-open-quick-adapt").onclick = () => {
        if (analysisPop) analysisPop.classList.add("hidden");
        if (analysisBtn) analysisBtn.setAttribute("aria-expanded", "false");
        openQuickAdaptModal();
      };
    }
    if ($("#btn-open-career-hub")) {
      $("#btn-open-career-hub").onclick = () => {
        if (analysisPop) analysisPop.classList.add("hidden");
        if (analysisBtn) analysisBtn.setAttribute("aria-expanded", "false");
        openCareerHubModal();
      };
    }
    $$("[data-age-days]").forEach((chip) => {
      chip.onclick = () => {
        $$("[data-age-days]").forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        if ($("#inp-job-max-days")) $("#inp-job-max-days").value = chip.dataset.ageDays || "14";
      };
    });
    if ($("#inp-job-max-days")) {
      $("#inp-job-max-days").addEventListener("input", (e) => {
        const val = String(e.target.value || "").trim();
        $$("[data-age-days]").forEach((c) => {
          c.classList.toggle("active", c.dataset.ageDays === val);
        });
      });
    }
    $("#btn-suggest-run").onclick = runSuggestions;

    // Carta de recomendación con SenseNova
    $$(".rec-mode-card").forEach((card) => {
      card.onclick = () => setRecMode(card.dataset.recMode);
    });
    $$(".rec-step-pill").forEach((pill) => {
      pill.onclick = () => {
        const target = Number(pill.dataset.recStep || 0);
        if (target > 0 && target < _recState.step && !_recState.busy) {
          setRecStep(target);
        }
      };
    });
    if ($("#btn-rec-ask-questions")) {
      $("#btn-rec-ask-questions").onclick = () => requestRecQuestions("#rec-step1-status");
    }
    if ($("#btn-rec-skip-questions")) {
      $("#btn-rec-skip-questions").onclick = () =>
        generateRecOutput({ skipQuestions: true, statusSelector: "#rec-step1-status" });
    }
    if ($("#btn-rec-back-1")) {
      $("#btn-rec-back-1").onclick = () => setRecStep(1);
    }
    if ($("#btn-rec-regen-questions")) {
      $("#btn-rec-regen-questions").onclick = () => requestRecQuestions("#rec-step2-status");
    }
    if ($("#btn-rec-generate")) {
      $("#btn-rec-generate").onclick = () => generateRecOutput({ statusSelector: "#rec-step2-status" });
    }
    if ($("#btn-rec-back-2")) {
      $("#btn-rec-back-2").onclick = () => setRecStep(_recState.questions.length ? 2 : 1);
    }
    if ($("#btn-rec-guide-back-2")) {
      $("#btn-rec-guide-back-2").onclick = () => setRecStep(_recState.questions.length ? 2 : 1);
    }
    $$(".rec-refine-chip").forEach((chip) => {
      chip.onclick = () => {
        const instr = chip.dataset.refine || "";
        if (instr) generateRecOutput({ refinement: instr, statusSelector: "#rec-step3-status" });
      };
    });
    if ($("#btn-rec-apply-refine")) {
      $("#btn-rec-apply-refine").onclick = () => {
        const inp = $("#inp-rec-refine-custom");
        const val = (inp && inp.value || "").trim();
        if (!val) {
          showToast("Escribe qué ajuste quieres pedirle a SenseNova.");
          return;
        }
        generateRecOutput({ refinement: val, statusSelector: "#rec-step3-status" });
      };
    }
    if ($("#btn-rec-copy-full")) {
      $("#btn-rec-copy-full").onclick = () =>
        copyRecText(readFullEditorAsLetter().plain_text, "Carta");
    }
    if ($("#btn-rec-download-pdf")) {
      $("#btn-rec-download-pdf").onclick = () => downloadRecLetterPdf(false);
    }
    if ($("#btn-rec-copy-guide-draft")) {
      $("#btn-rec-copy-guide-draft").onclick = () =>
        copyRecText(($("#inp-rec-guide-draft") || {}).value || "", "Borrador");
    }
    if ($("#btn-rec-guide-download-pdf")) {
      $("#btn-rec-guide-download-pdf").onclick = () => downloadRecLetterPdf(true);
    }
    if ($("#btn-rec-switch-to-full")) {
      $("#btn-rec-switch-to-full").onclick = () =>
        generateRecOutput({ forceMode: "full", statusSelector: "#rec-step3-status" });
    }

    // Gemini selector & Mapeo laboral
    if ($("#sel-gemini-model-top")) {
      $("#sel-gemini-model-top").onchange = (e) => {
        localStorage.setItem(GEMINI_MODEL_KEY, e.target.value || DEFAULT_GEMINI_MODEL);
        renderJobSearchMeta();
        updateGeminiUsageBadge();
      };
    }
    if ($("#btn-gemini-refresh-top")) {
      $("#btn-gemini-refresh-top").onclick = () => loadGeminiModels(true);
    }
    if ($("#btn-job-open-byok")) {
      $("#btn-job-open-byok").onclick = () => {
        $("#modal-job-search")?.classList.add("hidden");
        openByokKeysModal();
      };
    }
    if ($("#btn-job-open-device-code")) {
      $("#btn-job-open-device-code").onclick = () => {
        $("#modal-job-search")?.classList.add("hidden");
        openDeviceCodeModal();
      };
    }
    if ($("#btn-job-search-run")) $("#btn-job-search-run").onclick = runJobSearch;
    if ($("#sel-job-sort")) {
      $("#sel-job-sort").onchange = (e) => {
        const val = ["match", "freshness", "strategic"].includes(e.target.value) ? e.target.value : "match";
        try { localStorage.setItem(JOBS_SORT_KEY, val); } catch (err) {}
      };
    }
    if ($("#inp-job-radius-km")) $("#inp-job-radius-km").addEventListener("input", updateJobRadiusTimeHint);
    if ($("#btn-mode-transit")) $("#btn-mode-transit").onclick = () => setJobTransportMode("transit");
    if ($("#btn-mode-car")) $("#btn-mode-car").onclick = () => setJobTransportMode("car");
    if ($("#btn-job-regen-kw")) $("#btn-job-regen-kw").onclick = () => loadJobKeywords(true);
    if ($("#inp-job-add-kw")) {
      $("#inp-job-add-kw").addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === ",") {
          e.preventDefault();
          const val = e.target.value.replace(/,$/, "");
          addJobKeyword(val);
          e.target.value = "";
        }
      });
    }
    if ($("#inp-job-address")) {
      $("#inp-job-address").addEventListener("input", (e) => {
        const val = e.target.value;
        _jobHomeCoords = null;
        localStorage.removeItem(JOBS_COORDS_KEY);
        localStorage.setItem(JOBS_ADDR_KEY, val);
        if (_addrSuggestTimer) clearTimeout(_addrSuggestTimer);
        _addrSuggestTimer = setTimeout(() => fetchAddressSuggestions(val), 380);
      });
      document.addEventListener("click", (e) => {
        if (!e.target.closest(".address-autocomplete-wrap")) hideAddressSuggestions();
      });
    }
    if ($("#btn-job-adapt-copy")) {
      $("#btn-job-adapt-copy").onclick = async () => {
        if (!_lastAdaptSummaryText) return;
        try {
          await navigator.clipboard.writeText(_lastAdaptSummaryText);
          showToast("Resumen adaptado copiado al portapapeles.");
        } catch (err) {
          showToast("No se pudo copiar automáticamente.", true);
        }
      };
    }
    if ($("#btn-job-adapt-download-pdf")) {
      $("#btn-job-adapt-download-pdf").onclick = downloadAdaptedAtsPdf;
    }
    if ($("#btn-adapt-generate")) {
      $("#btn-adapt-generate").onclick = runFreeOfferAdapt;
    }
    if ($("#btn-adapt-fetch-url")) {
      $("#btn-adapt-fetch-url").onclick = () =>
        fetchOfferUrlInto("#inp-adapt-url", "#inp-adapt-desc", "#inp-adapt-title", "#inp-adapt-company", $("#job-adapt-status"));
    }

    // Primary Export Dual PDF CTA
    $("#btn-export-both").onclick = exportBothPdfs;

    // Modals
    $$("[data-close]").forEach((btn) => {
      btn.onclick = () => {
        const target = $(`#${btn.dataset.close}`);
        if (target) target.classList.add("hidden");
      };
    });
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        $$(".modal-backdrop").forEach((m) => m.classList.add("hidden"));
        if (morePop) morePop.classList.add("hidden");
        if (moreBtn) moreBtn.setAttribute("aria-expanded", "false");
        if (analysisPop) analysisPop.classList.add("hidden");
        if (analysisBtn) analysisBtn.setAttribute("aria-expanded", "false");
      }
    });
    $("#btn-ats-audit").onclick = () => {
      $("#modal-ats").classList.remove("hidden");
      runAtsAudit();
    };
    $("#btn-run-audit").onclick = runAtsAudit;
    $("#btn-match-jd").onclick = runAtsAudit;
    if ($("#btn-jd-fetch-url")) {
      $("#btn-jd-fetch-url").onclick = () =>
        fetchOfferUrlInto("#inp-jd-url", "#inp-jd-text", null, null, null);
    }
    if ($("#btn-semantic-jd")) {
      $("#btn-semantic-jd").onclick = runSemanticAtsAnalysis;
    }

    $("#btn-backups").onclick = () => {
      renderBackupsModal();
      $("#modal-backups").classList.remove("hidden");
    };
    $("#inp-import-json").onchange = (e) => uploadImport("/api/import/json", e.target.files[0]);
    $("#inp-import-xlsx").onchange = (e) => uploadImport("/api/import/xlsx", e.target.files[0]);

    // Importador PDF / Word (.docx) con SenseNova IA
    const openImportDocModal = () => {
      state.pendingImportedMaster = null;
      const inp = $("#inp-import-document");
      const status = $("#import-doc-status");
      const prev = $("#import-doc-preview");
      const applyBtn = $("#btn-import-doc-apply");
      if (inp) inp.value = "";
      if (status) status.textContent = "Ningún archivo cargado todavía.";
      if (prev) {
        prev.innerHTML = "";
        prev.classList.add("hidden");
      }
      if (applyBtn) applyBtn.classList.add("hidden");
      const modal = $("#modal-import-doc");
      if (modal) modal.classList.remove("hidden");
    };
    if ($("#btn-import-doc")) $("#btn-import-doc").onclick = openImportDocModal;
    if ($("#btn-open-import-doc")) $("#btn-open-import-doc").onclick = openImportDocModal;
    if ($("#btn-import-doc-banner")) $("#btn-import-doc-banner").onclick = openImportDocModal;

    $$("[data-font-scale]").forEach((btn) => {
      btn.onclick = () => {
        commitChange(() => { setEditableLayoutField("fontScale", btn.dataset.fontScale); }, { reRenderEditors: true });
      };
    });
    $$("[data-side-margin], [data-nav-margin]").forEach((btn) => {
      btn.onclick = () => {
        const val = btn.dataset.sideMargin || btn.dataset.navMargin;
        commitChange(() => { setEditableLayoutField("sideMargin", val); }, { reRenderEditors: true });
      };
    });

    const inpDoc = $("#inp-import-document");
    if (inpDoc) {
      inpDoc.onchange = async (e) => {
        const file = e.target.files && e.target.files[0];
        if (!file) return;
        const status = $("#import-doc-status");
        const prev = $("#import-doc-preview");
        const applyBtn = $("#btn-import-doc-apply");
        state.pendingImportedMaster = null;
        if (applyBtn) applyBtn.classList.add("hidden");
        if (status) status.textContent = `Extrayendo texto y analizando "${file.name}" con SenseNova...`;
        if (prev) {
          prev.classList.remove("hidden");
          prev.innerHTML = `<span class="muted-small">Procesando documento con SenseNova IA... Esto puede tardar unos segundos.</span>`;
        }
        const fd = new FormData();
        fd.append("file", file);
        fd.append("settings", JSON.stringify(currentAiSelection()));
        try {
          const res = await fetch("/api/import/document", { method: "POST", body: fd });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || "No se pudo interpretar el documento.");
          state.pendingImportedMaster = data.master;
          const sum = data.summary || {};
          if (status) {
            status.textContent = `Analizado con ${data.model || "SenseNova"} (${data.extractedChars || 0} caracteres).`;
          }
          if (prev) {
            prev.innerHTML = `
              <div><strong>Nombre detectado:</strong> ${escHtml(sum.fullName || "—")}</div>
              <div><strong>Titular:</strong> ${escHtml(sum.headline || "—")}</div>
              <div><strong>Contacto:</strong> ${escHtml([sum.email, sum.phone].filter(Boolean).join(" · ") || "—")}</div>
              <div><strong>Contenido extraído:</strong> ${sum.sectionsCount || 0} secciones · ${sum.itemsCount || 0} registros · ${sum.skillsCount || 0} habilidades</div>
              <div class="muted-small" style="margin-top:6px;">Al confirmar, se creará automáticamente un respaldo de tu CV actual antes de aplicar los datos nuevos.</div>
            `;
          }
          if (applyBtn) applyBtn.classList.remove("hidden");
          fetchAiStatus(false);
        } catch (err) {
          if (status) status.textContent = "Error al analizar documento.";
          if (prev) prev.innerHTML = `<span class="muted-small" style="color:var(--ui-danger);">${escHtml(err.message)}</span>`;
          showToast(escHtml(err.message), true);
        }
      };
    }

    const applyImportBtn = $("#btn-import-doc-apply");
    if (applyImportBtn) {
      applyImportBtn.onclick = async () => {
        if (!state.pendingImportedMaster) return;
        applyImportBtn.disabled = true;
        try {
          const res = await fetch("/api/cv", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              master: state.pendingImportedMaster,
              backupLabel: "pre_import_doc",
            }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || "No se pudo guardar el CV importado.");
          state.master = data.master;
          state.backups = data.backups || state.backups;
          state.pendingImportedMaster = null;
          if (!state.master.photo || state.master.photo.enabled === false) {
            state.photoDataUri = "";
            state.photoInfo = { exists: false };
          }
          ensureMasterDefaults();
          renderAllEditors();
          refreshLivePreview();
          const modal = $("#modal-import-doc");
          if (modal) modal.classList.add("hidden");
          showToast("Nuevo CV aplicado desde documento (respaldo previo guardado).");
        } catch (err) {
          showToast(escHtml(err.message), true);
        } finally {
          applyImportBtn.disabled = false;
        }
      };
    }
  }

  async function refreshCroppedPhoto() {
    try {
      const res = await fetch("/api/photo/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ photo: state.master.photo }),
      });
      const data = await res.json();
      state.photoDataUri = data.photoDataUri;
      if (data.warning) showToast(escHtml(data.warning), true);
      if (state.photoDataUri) $("#photo-preview-thumb").src = state.photoDataUri;
      refreshLivePreview();
    } catch (err) {
      console.error(err);
    }
  }

  async function refreshQrSvg(url) {
    try {
      const res = await fetch("/api/qr", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      });
      const data = await res.json();
      if (!res.ok || data.error) {
        showToast(`No se pudo generar el QR: ${escHtml((data && data.error) || "URL no válida")}`, true);
        return;
      }
      state.qrSvg = data.qrSvg || "";
      $("#qr-mini-preview").innerHTML = state.qrSvg || "<span class=\"muted-small\">Sin URL</span>";
      refreshLivePreview();
    } catch (err) {
      console.error(err);
    }
  }

  async function exportBothPdfs() {
    const btn = $("#btn-export-both");
    btn.disabled = true;
    btn.innerHTML = `<span class="cta-icon">⏳</span><span>Generando PDFs...</span>`;
    try {
      clearTimeout(state.saveTimer);
      const res = await fetch("/api/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          master: state.master,
          presetId: state.master.activePresetId,
          lang: state.master.activeLanguage,
          openFiles: getEditableLayout().openAfterExport !== false,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Error exportando PDFs");
      setSaveBadge("saved");
      const warnings = Array.isArray(data.warnings) ? data.warnings : [];
      showToast(
        `<strong>¡Ambos PDFs generados!</strong><br>` +
        `1. <code>${escHtml(data.ats.filename)}</code> (${data.ats.pages} pág., ${data.ats.linksCount} links)<br>` +
        `2. <code>${escHtml(data.visual.filename)}</code> (${data.visual.pages} pág., ${data.visual.linksCount} links)` +
        (warnings.length
          ? `<br><br><strong>⚠ Revisión de integridad:</strong><br>${warnings.map((w) => escHtml(w)).join("<br>")}`
          : "")
      , warnings.length > 0);
    } catch (err) {
      showToast(escHtml(err.message), true);
    } finally {
      btn.disabled = false;
      btn.innerHTML = `<span class="cta-icon">⬇</span><span>GENERAR ARCHIVOS</span>`;
    }
  }

  async function runAtsAudit() {
    const auditBtn = $("#btn-run-audit");
    const matchBtn = $("#btn-match-jd");
    if (auditBtn) auditBtn.disabled = true;
    if (matchBtn) matchBtn.disabled = true;
    $("#audit-checks").innerHTML = `<span class="muted-small">Extrayendo y auditando PDF ATS real...</span>`;
    try {
      const res = await fetch("/api/ats-audit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          master: state.master,
          presetId: state.master.activePresetId,
          lang: state.master.activeLanguage,
          jobDescription: $("#inp-jd-text").value,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Error en auditoría ATS");

      const { audit, jobMatch } = data;
      $("#audit-checks").innerHTML = (audit.checks || [])
        .map(
          (c) => `
          <div class="audit-check ${escHtml(c.status)}">
            <strong>${c.status === "pass" ? "✓" : c.status === "warn" ? "⚠" : "✕"} ${escHtml(c.title)}</strong>
            <span>${escHtml(c.detail)}</span>
          </div>`
        )
        .join("");

      const rvBox = $("#audit-robot-view");
      const rv = audit.robotView || null;
      if (rvBox && rv) {
        rvBox.classList.remove("hidden");
        const kwsHtml = (rv.topDetectedKeywords || [])
          .map((k) => `<span class="kw-chip">${escHtml(k)}</span>`)
          .join("");
        rvBox.innerHTML = `
          <div class="robot-view-head">
            <h4>🤖 Vista Robot ATS (cómo te parsea el filtro)</h4>
            <span class="robot-score-pill">Legibilidad: ${Number(rv.readabilityScore || 0)}/100</span>
          </div>
          <div class="robot-view-grid">
            <div class="robot-kv"><span>Nombre detectado</span><strong>${escHtml(rv.detectedName || "—")}</strong></div>
            <div class="robot-kv"><span>Titular / Cargo</span><strong>${escHtml(rv.detectedHeadline || "—")}</strong></div>
            <div class="robot-kv"><span>Ubicación</span><strong>${escHtml(rv.detectedLocation || "—")}</strong></div>
            <div class="robot-kv"><span>Exp. estimada</span><strong>${Number(rv.estimatedYearsExp || 0)} año(s) · ${Number(rv.pages || 1)} pág.</strong></div>
            <div class="robot-kv"><span>Correo</span><strong>${escHtml(rv.detectedEmail || "—")}</strong></div>
            <div class="robot-kv"><span>Teléfono</span><strong>${escHtml(rv.detectedPhone || "—")}</strong></div>
          </div>
          ${kwsHtml ? `<div><span class="muted-small">Top palabras clave que ve el bot:</span><div class="kw-chips" style="margin-top:4px;">${kwsHtml}</div></div>` : ""}
        `;
      } else if (rvBox) {
        rvBox.classList.add("hidden");
      }

      $("#audit-raw-text").textContent = audit.extracted.text || "";

      const jdBox = $("#jd-match-results");
      if (jobMatch && jobMatch.totalKeywords > 0) {
        jdBox.classList.remove("hidden");
        jdBox.innerHTML = `
          <div class="jd-score-row">
            <div class="jd-score-big">${jobMatch.coveragePct}%</div>
            <div>
              <strong>Cobertura de palabras clave (${jobMatch.matchedKeywords.length}/${jobMatch.totalKeywords})</strong>
              <div class="muted-small">${escHtml((jobMatch.suggestions || []).join(" "))}</div>
            </div>
          </div>
          <div><strong class="muted-small">Coincidencias encontradas:</strong>
            <div class="kw-chips">${jobMatch.matchedKeywords.map((k) => `<span class="kw-chip hit">${escHtml(k)}</span>`).join("")}</div>
          </div>
          <div><strong class="muted-small">Términos ausentes en tu CV:</strong>
            <div class="kw-chips">${jobMatch.missingKeywords.length ? jobMatch.missingKeywords.map((k) => `<span class="kw-chip miss">${escHtml(k)}</span>`).join("") : "<span class='muted-small'>¡Ninguno!</span>"}</div>
          </div>`;
      } else {
        jdBox.classList.add("hidden");
      }
    } catch (err) {
      $("#audit-checks").innerHTML = `<div class="audit-check fail"><strong>Error</strong><span>${escHtml(err.message)}</span></div>`;
    } finally {
      if (auditBtn) auditBtn.disabled = false;
      if (matchBtn) matchBtn.disabled = false;
    }
  }

  async function fetchOfferUrlInto(urlSel, textSel, titleSel, companySel, statusEl) {
    const urlVal = ($(urlSel)?.value || "").trim();
    if (!urlVal) {
      showToast("Pega primero la URL de la oferta laboral.", true);
      return;
    }
    if (statusEl) statusEl.textContent = "Leyendo oferta desde la URL…";
    try {
      const data = await postJson("/api/offer/fetch-url", { url: urlVal });
      if (!data.ok || !data.text) {
        showToast(escHtml(data.message || "No se pudo leer automáticamente; pega el texto manualmente."), true);
        if (statusEl) statusEl.textContent = data.message || "";
        return;
      }
      if ($(textSel)) $(textSel).value = data.text;
      if (titleSel && $(titleSel) && data.title && !$(titleSel).value.trim()) $(titleSel).value = data.title;
      if (companySel && $(companySel) && data.company && !$(companySel).value.trim()) $(companySel).value = data.company;
      if (statusEl) statusEl.textContent = data.message || "Oferta cargada.";
      showToast("Oferta cargada desde la URL.");
    } catch (err) {
      showToast(escHtml(err.message || "Error al leer URL."), true);
      if (statusEl) statusEl.textContent = "";
    }
  }

  async function runSemanticAtsAnalysis() {
    if (!state.master) return;
    const btn = $("#btn-semantic-jd");
    const box = $("#jd-semantic-results");
    const urlVal = ($("#inp-jd-url")?.value || "").trim();
    const jdVal = ($("#inp-jd-text")?.value || "").trim();
    if (!urlVal && jdVal.length < 30) {
      showToast("Pega el enlace o la descripción de la oferta para analizar con IA.", true);
      return;
    }
    if (btn) btn.disabled = true;
    if (box) {
      box.classList.remove("hidden");
      box.innerHTML = `<div class="muted-small">🤖 Simulando filtro ATS corporativo con Multi-IA…</div>`;
    }
    try {
      const data = await postJson("/api/ats-semantic", {
        master: state.master,
        presetId: state.master.activePresetId,
        lang: getActiveLang(),
        url: urlVal,
        jobDescription: jdVal,
        settings: currentAiSelection(),
      });
      if (data.fetchedText && $("#inp-jd-text") && !jdVal) {
        $("#inp-jd-text").value = data.fetchedText;
      }
      const a = data.analysis || {};
      const mustHit = (a.mustHaveMatched || []).map((k) => `<span class="kw-chip hit">✓ ${escHtml(k)}</span>`).join("");
      const mustMiss = (a.mustHaveMissing || []).map((k) => `<span class="kw-chip miss">✕ ${escHtml(k)}</span>`).join("");
      const niceHit = (a.niceToHaveMatched || []).map((k) => `<span class="kw-chip hit">✓ ${escHtml(k)}</span>`).join("");
      const niceMiss = (a.niceToHaveMissing || []).map((k) => `<span class="kw-chip miss">${escHtml(k)}</span>`).join("");
      const syns = (a.synonymsDetected || [])
        .map((s) => `<span class="kw-chip">${escHtml(s.cvTerm)} ≈ ${escHtml(s.jobTerm)}</span>`)
        .join("");
      const tips = (a.actionableTips || []).map((t) => `<li>${escHtml(t)}</li>`).join("");

      if (box) {
        box.innerHTML = `
          <div class="jd-score-row">
            <div class="jd-score-big">${Number(a.passProbability || 0)}%</div>
            <div>
              <strong>Probabilidad de pasar filtro ATS (${escHtml(data.model || "Multi-IA")})</strong>
              <div class="muted-small">${escHtml(a.verdict || "")}</div>
            </div>
          </div>
          <div class="semantic-grid">
            <div class="semantic-box">
              <h5>Requisitos Excluyentes</h5>
              <div class="kw-chips">${mustHit}${mustMiss || (!mustHit ? "<span class='muted-small'>Sin datos</span>" : "")}</div>
            </div>
            <div class="semantic-box">
              <h5>Requisitos Deseables</h5>
              <div class="kw-chips">${niceHit}${niceMiss || (!niceHit ? "<span class='muted-small'>Sin datos</span>" : "")}</div>
            </div>
          </div>
          ${syns ? `<div style="margin-top:8px;"><strong class="muted-small">Sinónimos reconocidos:</strong><div class="kw-chips">${syns}</div></div>` : ""}
          ${tips ? `<div style="margin-top:8px;"><strong class="muted-small">Cómo subir tu puntaje ahora:</strong><ul class="suggest-list">${tips}</ul></div>` : ""}
          <div class="btn-row" style="margin-top:10px;">
            <button type="button" id="btn-ats-to-adapt" class="cta-btn small">🎯 Adaptar y Descargar PDF ATS para esta oferta</button>
          </div>
        `;
        const btnAdapt = $("#btn-ats-to-adapt");
        if (btnAdapt) {
          btnAdapt.onclick = () => {
            $("#modal-ats").classList.add("hidden");
            openQuickAdaptModal({
              url: ($("#inp-jd-url")?.value || "").trim(),
              title: (data.fetchedOffer && data.fetchedOffer.title) || "",
              company: (data.fetchedOffer && data.fetchedOffer.company) || "",
              description: ($("#inp-jd-text")?.value || "").trim(),
            });
          };
        }
      }
    } catch (err) {
      if (box) {
        box.innerHTML = `<div class="audit-check fail"><strong>Error en análisis semántico</strong><span>${escHtml(err.message)}</span></div>`;
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function renderBackupsModal() {
    const list = $("#backups-list");
    if (!state.backups.length) {
      list.innerHTML = `<span class="muted-small">Aún no hay respaldos anteriores. Se crean automáticamente en cada edición.</span>`;
      return;
    }
    list.innerHTML = state.backups
      .map(
        (b) => `
        <div class="backup-row">
          <div>
            <strong>${escHtml(b.filename)}</strong>
            <div class="muted-small">${escHtml(b.modifiedAt)} · ${b.sizeKb} KB</div>
          </div>
          <button type="button" class="secondary-btn restore-btn" data-file="${escHtml(b.filename)}">Restaurar</button>
        </div>`
      )
      .join("");
    list.querySelectorAll(".restore-btn").forEach((btn) => {
      btn.onclick = async () => {
        if (!confirm(`¿Restaurar la versión "${btn.dataset.file}"?`)) return;
        const res = await fetch(`/api/backups/${encodeURIComponent(btn.dataset.file)}/restore`, { method: "POST" });
        const data = await res.json();
        if (res.ok) {
          state.master = data.master;
          state.photoDataUri = data.photoDataUri;
          state.backups = data.backups || [];
          renderAllEditors();
          refreshLivePreview();
          renderBackupsModal();
          showToast("Versión restaurada correctamente.");
        } else {
          showToast(escHtml(data.error || "Error al restaurar"), true);
        }
      };
    });
  }

  async function uploadImport(endpoint, file) {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await fetch(endpoint, { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Error importando archivo");
      state.master = data.master;
      state.photoDataUri = data.photoDataUri || "";
      if (!state.master.photo || state.master.photo.enabled === false) {
        state.photoDataUri = "";
        state.photoInfo = { exists: false };
      }
      state.backups = data.backups || [];
      renderAllEditors();
      refreshLivePreview();
      renderBackupsModal();
      showToast("Datos importados y respaldo previo guardado.");
    } catch (err) {
      showToast(escHtml(err.message), true);
    }
  }

  function activateTabFromHash() {
    const raw = (location.hash || "").replace(/^#/, "").trim();
    if (!raw) return;
    const tab = raw.startsWith("tab-") ? raw.slice(4) : raw;
    if (tab === "ia") {
      const btn = $$(".tab-btn").find((b) => b.dataset.tab === "apariencia");
      if (btn) btn.click();
      activateDesignSubtab("studio");
      return;
    }
    const btn = $$(".tab-btn").find((b) => b.dataset.tab === tab);
    if (btn) btn.click();
  }

  /* ================= ACTUALIZACIONES AUTOMÁTICAS DESDE GITHUB ================= */
  let _latestUpdateInfo = null;

  function renderUpdateCorner(info) {
    const card = $("#update-corner-card");
    const verTag = $("#app-version-tag");
    if (verTag && info && info.currentVersion) {
      verTag.textContent = `v${info.currentVersion}`;
    }
    if (!card || !info || !info.updateAvailable) {
      if (card) card.classList.add("hidden");
      return;
    }
    const dismissedVer = (() => {
      try { return sessionStorage.getItem("cvstudio.dismissedUpdate") || ""; } catch (e) { return ""; }
    })();
    if (dismissedVer === info.latestVersion && !info._manual) return;

    const titleEl = $("#update-corner-title");
    const badgeEl = $("#update-corner-badge");
    const notesEl = $("#update-corner-notes");
    if (titleEl) titleEl.textContent = `Nueva versión v${info.latestVersion}`;
    if (badgeEl) {
      badgeEl.classList.toggle("hidden", !info.recommended);
    }
    if (notesEl) {
      notesEl.textContent = info.notes || "Hay mejoras disponibles listas para instalar.";
    }
    card.classList.remove("hidden");
  }

  async function checkForAppUpdates(force = false) {
    try {
      const res = await fetch(`/api/update/status${force ? "?force=1" : ""}`);
      if (!res.ok) return;
      const data = await res.json();
      _latestUpdateInfo = data;
      if (force) data._manual = true;
      renderUpdateCorner(data);
      if (force) {
        if (!data.configured) {
          showToast(`Versión actual v${escHtml(data.currentVersion || "2.0.0")}. Repositorio de actualizaciones aún no configurado.`);
        } else if (!data.ok) {
          showToast(escHtml(data.error || "No se pudo comprobar actualizaciones."), true);
        } else if (data.updateAvailable) {
          showToast(`¡Nueva versión v${escHtml(data.latestVersion)} disponible!`);
        } else {
          showToast(`CV Studio está al día (v${escHtml(data.currentVersion)}).`);
        }
      }
    } catch (err) {
      if (force) showToast("No se pudo comprobar actualizaciones (sin conexión).", true);
    }
  }

  async function applyAppUpdate() {
    const btnApply = $("#btn-update-apply");
    const btnDismiss = $("#btn-update-dismiss");
    const statusEl = $("#update-corner-status");
    if (btnApply) {
      btnApply.disabled = true;
      btnApply.textContent = "⏳ Descargando...";
    }
    if (btnDismiss) btnDismiss.disabled = true;
    if (statusEl) {
      statusEl.textContent = "Descargando actualización y protegiendo tus datos...";
      statusEl.classList.remove("hidden");
    }
    try {
      const res = await fetch("/api/update/apply", { method: "POST" });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        throw new Error(data.error || "No se pudo aplicar la actualización.");
      }
      if (btnApply) {
        btnApply.textContent = "🔄 Reiniciando...";
      }
      if (statusEl) {
        statusEl.textContent = "Aplicando actualización y reiniciando CV Studio... Espera unos segundos.";
      }
      const targetVer = data.targetVersion || "";
      let attempts = 0;
      const pollRestart = setInterval(async () => {
        attempts += 1;
        if (attempts > 35) {
          clearInterval(pollRestart);
          if (btnApply) btnApply.textContent = "✓ Lista";
          if (statusEl) statusEl.textContent = "Actualización aplicada. Si no recarga sola, cierra y vuelve a abrir CV Studio desde tu Escritorio.";
          return;
        }
        try {
          const ping = await fetch("/api/update/status", { cache: "no-store" });
          if (ping.ok) {
            const info = await ping.json();
            if (!targetVer || info.currentVersion === targetVer || attempts >= 5) {
              clearInterval(pollRestart);
              location.reload();
            }
          }
        } catch (e) {
          // El servidor está reiniciando; seguimos esperando.
        }
      }, 1000);
    } catch (err) {
      if (btnApply) {
        btnApply.disabled = false;
        btnApply.textContent = "⬆ Actualizar ahora";
      }
      if (btnDismiss) btnDismiss.disabled = false;
      if (statusEl) {
        statusEl.textContent = err.message || "Error al actualizar.";
      }
      showToast(escHtml(err.message || "No se pudo actualizar."), true);
    }
  }

  async function openDeviceCodeModal() {
    const menu = $("#more-menu-popover");
    if (menu) menu.classList.add("hidden");
    const modal = $("#modal-device-code");
    const valEl = $("#device-code-value");
    const tierEl = $("#device-code-tier");
    if (valEl) valEl.textContent = "····-····";
    if (tierEl) tierEl.textContent = "Consultando identificador del equipo...";
    if (modal) modal.classList.remove("hidden");
    try {
      const res = await fetch("/api/device-code");
      const data = await res.json();
      if (!res.ok || !data.code) throw new Error("No se pudo obtener el código.");
      if (valEl) valEl.textContent = data.code;
      const tier = data.accessTier && data.accessTier.tier;
      const tierLabel =
        tier === "tier1"
          ? "Estado actual: Claves Full activas (IA + Mapeo laboral)."
          : tier === "tier2"
            ? "Estado actual: Claves Básica activas (IA SenseNova)."
            : "Estado actual: Sin claves activas (modo público / IA local).";
      if (tierEl) tierEl.textContent = tierLabel;
    } catch (err) {
      if (valEl) valEl.textContent = "ERROR";
      if (tierEl) tierEl.textContent = "No se pudo leer el código de este equipo.";
    }
  }

  const BYOK_KEY_NAMES = [
    "MISTRAL_API_KEY",
    "OPENROUTER_API_KEY",
    "GROQ_API_KEY",
    "GEMINI_API_KEY",
    "SENSENOVA_API_KEY",
  ];
  let _byokClearedKeys = new Set();

  /* ========================================================================
     CENTRAL DE EMPLEO (CRM, TIMING, BOLSAS, RADAR, COMPARADOR, KIT & ENTREVISTA)
     ======================================================================== */
  let _crmFilterStatus = "all";
  let _boardsSectorFilter = "Todos";
  let _compareRows = [
    { title: "Opción A", company: "", netSalaryClp: 1100000, travelMinOneWay: 25, modality: "presencial", benefitsScore: 4 },
    { title: "Opción B", company: "", netSalaryClp: 1250000, travelMinOneWay: 65, modality: "presencial", benefitsScore: 3 },
  ];
  let _lastCareerAiPlainText = "";

  async function saveJobToCrm(job, status) {
    const presetObj = (state.master && state.master.presets || []).find((p) => p.id === state.master.activePresetId);
    const data = await postJson("/api/applications", {
      title: job.title || "",
      company: job.company || "",
      portal: job.portal || "Mapeo",
      location: job.location || "",
      modality: job.modality || "",
      salaryText: job.salaryText || "",
      travelTimeText: job.travelTimeText || "",
      matchScore: job.matchScore || 0,
      url: job.url || "",
      status: status || "applied",
      presetId: state.master ? state.master.activePresetId : "",
      presetName: presetObj ? presetObj.name : "",
      notes: job.matchReason || "",
    });
    _careerHubSummary = data;
    _knownCrmUrls = new Set((data.knownUrls || []).map((u) => String(u).toLowerCase()));
    showToast(status === "queued" ? "Guardada en tu Cola de Domingo Tarde." : "Postulación registrada en tu CRM.");
    return data;
  }

  function activateCareerHubTab(tabName) {
    const target = tabName || "crm";
    $$(".hub-tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.hubTab === target));
    $$(".hub-pane").forEach((p) => {
      const match = p.id === `hub-pane-${target}`;
      p.classList.toggle("active", match);
      p.classList.toggle("hidden", !match);
    });
    if (target === "boards") loadCorporateBoards();
    if (target === "radar") {
      const kwEl = $("#inp-radar-kw");
      const homeEl = $("#inp-radar-home");
      if (kwEl && !kwEl.value.trim() && state.master) {
        const hl = ((state.master.personal && state.master.personal.headline) || "").split(/[|•·/,-]/)[0].trim();
        const topSk = (state.master.skills || []).filter((s) => s && s.enabled !== false).slice(0, 2).map((s) => s.name);
        kwEl.value = [hl, ...topSk].filter(Boolean).join(", ");
      }
      if (homeEl && !homeEl.value.trim() && state.master && state.master.personal) {
        homeEl.value = state.master.personal.location || "";
      }
      const outEl = $("#hub-radar-output");
      if (outEl && !outEl.innerHTML.trim()) {
        outEl.innerHTML = '<div class="suggestions-empty">Pulsa <strong>📡 Escanear demanda (Gratis)</strong> arriba para consultar en vivo los 6 portales chilenos gratuitos con las palabras clave de tu CV (no consume tus 20 usos diarios de Gemini).</div>';
      }
    }
    if (target === "compare") renderCompareRows();
  }

  async function openCareerHubModal(initialTab = "crm") {
    const modal = $("#modal-career-hub");
    if (!modal) return;
    modal.classList.remove("hidden");
    activateCareerHubTab(initialTab);
    await loadCareerHubCrm();
  }

  async function loadCareerHubCrm() {
    try {
      const data = await fetch("/api/applications").then((r) => r.json());
      if (!data || !data.ok) return;
      _careerHubSummary = data;
      _knownCrmUrls = new Set((data.knownUrls || []).map((u) => String(u).toLowerCase()));
      if (data.timing) renderTimingBannerEl($("#hub-timing-banner"), data.timing);
      renderCareerHubCrm(data);
    } catch (e) {}
  }

  function renderCareerHubCrm(data) {
    const goal = Number(data.dailyGoal || 10);
    const todayApplied = Number(data.todayApplied || 0);
    const pct = Math.min(100, Math.round((todayApplied / Math.max(1, goal)) * 100));
    if ($("#hub-sprint-ratio")) $("#hub-sprint-ratio").textContent = `${todayApplied} / ${goal}`;
    if ($("#inp-hub-daily-goal")) $("#inp-hub-daily-goal").value = goal;
    if ($("#hub-sprint-fill")) $("#hub-sprint-fill").style.width = `${pct}%`;
    if ($("#hub-m-total")) $("#hub-m-total").textContent = String(data.totalApplied || 0);
    if ($("#hub-m-resp")) $("#hub-m-resp").textContent = `${data.responseRatePct || 0}%`;
    if ($("#hub-m-int")) $("#hub-m-int").textContent = `${data.interviewRatePct || 0}%`;
    if ($("#hub-m-queue")) $("#hub-m-queue").textContent = String(data.sundayQueueCount || 0);

    const listEl = $("#hub-crm-list");
    if (!listEl) return;
    const dueSet = new Set(data.followUpDueIds || []);
    const allItems = Array.isArray(data.items) ? data.items : [];
    const items = _crmFilterStatus === "all"
      ? allItems
      : allItems.filter((it) => it.status === _crmFilterStatus);

    if (!items.length) {
      listEl.innerHTML = '<div class="suggestions-empty">Aún no hay postulaciones en esta vista. Registra una desde Mapeo Laboral, Bolsas de Empresas o con "+ Registrar postulación manual".</div>';
      return;
    }

    const opts = [
      ["queued", "🕒 Cola Domingo"],
      ["applied", "✓ Postulado"],
      ["screening", "📞 Contacto/Test"],
      ["interview", "🎤 Entrevista"],
      ["offer", "🏆 Oferta"],
      ["discarded", "✕ Descartado"],
    ];

    listEl.innerHTML = items
      .map((it) => {
        const dueBadge = dueSet.has(it.id)
          ? `<span class="t-badge" style="border-color:var(--ui-amber);color:var(--ui-amber);">⏰ +7 días sin respuesta</span>`
          : "";
        const selectHtml = opts
          .map(([val, lbl]) => `<option value="${val}" ${it.status === val ? "selected" : ""}>${lbl}</option>`)
          .join("");
        const linkBtn = it.url
          ? `<a class="secondary-btn" href="${escHtml(it.url)}" target="_blank" rel="noopener noreferrer">Abrir ↗</a>`
          : "";
        return `
          <div class="hub-crm-card">
            <div class="hub-crm-card-head">
              <div>
                <h4 class="hub-crm-card-title">${escHtml(it.title)} — <span class="muted-small">${escHtml(it.company)}</span></h4>
                <div class="hub-crm-card-meta">
                  <span>🌐 ${escHtml(it.portal || "Manual")}</span>
                  ${it.location ? ` · <span>📌 ${escHtml(it.location)}</span>` : ""}
                  ${it.appliedDate ? ` · <span>📅 ${escHtml(it.appliedDate)}</span>` : ""}
                  ${it.presetName ? ` · <span>🎯 ${escHtml(it.presetName)}</span>` : ""}
                  ${dueBadge}
                </div>
              </div>
              <div class="hub-crm-actions">
                <select data-crm-status-sel="${escHtml(it.id)}">${selectHtml}</select>
                ${linkBtn}
                <button type="button" class="secondary-btn" data-crm-adapt="${escHtml(it.id)}">🎯 PDF</button>
                <button type="button" class="secondary-btn" data-crm-kit="${escHtml(it.id)}">💬 Kit</button>
                <button type="button" class="secondary-btn" data-crm-interview="${escHtml(it.id)}">🎤 Entrevista</button>
                <button type="button" class="icon-btn danger" data-crm-del="${escHtml(it.id)}" title="Eliminar">✕</button>
              </div>
            </div>
          </div>`;
      })
      .join("");

    listEl.querySelectorAll("[data-crm-status-sel]").forEach((sel) => {
      sel.onchange = async () => {
        const id = sel.dataset.crmStatusSel;
        const res = await fetch(`/api/applications/${encodeURIComponent(id)}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: sel.value }),
        });
        const payload = await res.json();
        if (res.ok && payload.ok) {
          _careerHubSummary = payload;
          renderCareerHubCrm(payload);
        }
      };
    });
    listEl.querySelectorAll("[data-crm-del]").forEach((btn) => {
      btn.onclick = async () => {
        const id = btn.dataset.crmDel;
        const res = await fetch(`/api/applications/${encodeURIComponent(id)}`, { method: "DELETE" });
        const payload = await res.json();
        if (res.ok && payload.ok) {
          _careerHubSummary = payload;
          renderCareerHubCrm(payload);
        }
      };
    });
    listEl.querySelectorAll("[data-crm-adapt]").forEach((btn) => {
      btn.onclick = () => {
        const it = allItems.find((x) => x.id === btn.dataset.crmAdapt);
        if (it) openQuickAdaptModal({ url: it.url || "", title: it.title || "", company: it.company || "", description: it.notes || "" });
      };
    });
    listEl.querySelectorAll("[data-crm-kit]").forEach((btn) => {
      btn.onclick = () => {
        const it = allItems.find((x) => x.id === btn.dataset.crmKit);
        if (it) openCareerAiKit(it);
      };
    });
    listEl.querySelectorAll("[data-crm-interview]").forEach((btn) => {
      btn.onclick = () => {
        const it = allItems.find((x) => x.id === btn.dataset.crmInterview);
        if (it) openCareerAiInterview(it);
      };
    });
  }

  async function loadCorporateBoards() {
    const kw = ($("#inp-boards-kw")?.value || "").trim();
    const res = await fetch(`/api/career/boards?q=${encodeURIComponent(kw)}`);
    const data = await res.json();
    if (!res.ok || !data.ok) return;
    const sectors = ["Todos", ...(data.sectors || [])];
    const secEl = $("#hub-boards-sectors");
    if (secEl) {
      secEl.innerHTML = sectors
        .map((s) => `<button type="button" class="age-chip ${s === _boardsSectorFilter ? "active" : ""}" data-board-sec="${escHtml(s)}">${escHtml(s)}</button>`)
        .join("");
      secEl.querySelectorAll("[data-board-sec]").forEach((b) => {
        b.onclick = () => {
          _boardsSectorFilter = b.dataset.boardSec || "Todos";
          loadCorporateBoards();
        };
      });
    }
    const grid = $("#hub-boards-grid");
    if (!grid) return;
    const rows = (data.boards || []).filter((b) => _boardsSectorFilter === "Todos" || b.sector === _boardsSectorFilter);
    grid.innerHTML = rows
      .map(
        (b) => `
        <div class="hub-board-card">
          <div>
            <strong>${escHtml(b.name)}</strong>
            <div class="hub-board-meta">${escHtml(b.sector)} · ${escHtml(b.atsType)}</div>
          </div>
          <div class="btn-row">
            <a class="cta-btn small" href="${escHtml(b.url)}" target="_blank" rel="noopener noreferrer">Abrir bolsa ↗</a>
            <button type="button" class="secondary-btn" data-board-crm="${escHtml(b.id)}">+ CRM</button>
          </div>
        </div>`
      )
      .join("");
    grid.querySelectorAll("[data-board-crm]").forEach((btn) => {
      btn.onclick = async () => {
        const b = rows.find((x) => x.id === btn.dataset.boardCrm);
        if (!b) return;
        await saveJobToCrm(
          { title: `Postulación en ${b.name}`, company: b.name, portal: b.atsType, url: b.url },
          "applied"
        );
        loadCareerHubCrm();
      };
    });
  }

  async function runRadarScan() {
    if (!state.master) return;
    const btn = $("#btn-radar-run");
    const status = $("#hub-radar-status");
    const out = $("#hub-radar-output");
    const rawKw = ($("#inp-radar-kw")?.value || "").trim();
    const kws = rawKw ? rawKw.split(",").map((s) => s.trim()).filter(Boolean) : null;
    const homeLoc = ($("#inp-radar-home")?.value || "").trim() || ((state.master.personal || {}).location || "");
    if (btn) btn.disabled = true;
    if (status) status.textContent = "Consultando los 6 portales chilenos gratuitos en vivo…";
    if (out) out.innerHTML = "";
    try {
      const data = await postJson("/api/career/radar", {
        master: state.master,
        presetId: state.master.activePresetId,
        lang: getActiveLang(),
        keywords: kws,
        homeLocation: homeLoc,
      });
      if (status) status.textContent = `${data.totalFound || 0} oferta(s) activas encontradas usando: ${(data.termsUsed || []).join(", ")}`;
      if (out) {
        out.innerHTML = (data.zones || [])
          .map(
            (z) => `
            <div class="hub-radar-zone">
              <div class="hub-radar-zone-head">
                <span>${escHtml(z.label)}</span>
                <span>${z.count} ofertas (${z.pct}%)</span>
              </div>
              <div class="progress-track"><div class="progress-fill" style="width:${Math.max(2, Math.min(100, z.pct))}%"></div></div>
              ${z.samples && z.samples.length ? `<div class="hub-radar-samples">${z.samples.map((s) => `<a href="${escHtml(s.url)}" target="_blank" rel="noopener noreferrer">• [${escHtml(s.portal)}] ${escHtml(s.title)} ↗</a>`).join("")}</div>` : ""}
            </div>`
          )
          .join("");
      }
    } catch (err) {
      if (status) status.textContent = err.message || "Error en radar regional.";
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function renderCompareRows() {
    const box = $("#hub-compare-rows");
    if (!box) return;
    box.innerHTML = _compareRows
      .map(
        (r, i) => `
        <div class="hub-compare-row">
          <input type="text" data-cmp-idx="${i}" data-cmp-f="title" value="${escHtml(r.title)}" placeholder="Cargo">
          <input type="text" data-cmp-idx="${i}" data-cmp-f="company" value="${escHtml(r.company)}" placeholder="Empresa">
          <input type="number" data-cmp-idx="${i}" data-cmp-f="netSalaryClp" value="${Number(r.netSalaryClp || 0)}" step="50000" placeholder="Líquido CLP">
          <input type="number" data-cmp-idx="${i}" data-cmp-f="travelMinOneWay" value="${Number(r.travelMinOneWay || 0)}" min="0" max="180" placeholder="Min ida">
          <select data-cmp-idx="${i}" data-cmp-f="modality">
            <option value="presencial" ${r.modality === "presencial" ? "selected" : ""}>Presencial</option>
            <option value="hibrido" ${r.modality === "hibrido" ? "selected" : ""}>Híbrido</option>
            <option value="remoto" ${r.modality === "remoto" ? "selected" : ""}>Remoto</option>
          </select>
          <input type="number" data-cmp-idx="${i}" data-cmp-f="benefitsScore" value="${Number(r.benefitsScore || 3)}" min="1" max="5" title="Beneficios 1-5">
          <button type="button" class="icon-btn danger" data-cmp-del="${i}" title="Quitar">✕</button>
        </div>`
      )
      .join("");
    box.querySelectorAll("[data-cmp-idx]").forEach((el) => {
      el.onchange = () => {
        const i = Number(el.dataset.cmpIdx);
        const f = el.dataset.cmpF;
        if (_compareRows[i]) {
          _compareRows[i][f] = el.type === "number" ? Number(el.value || 0) : el.value;
        }
      };
    });
    box.querySelectorAll("[data-cmp-del]").forEach((btn) => {
      btn.onclick = () => {
        const i = Number(btn.dataset.cmpDel);
        if (_compareRows.length > 1) {
          _compareRows.splice(i, 1);
          renderCompareRows();
        }
      };
    });
  }

  async function runOfferComparison() {
    const out = $("#hub-compare-results");
    if (!out) return;
    const data = await postJson("/api/career/compare", { offers: _compareRows });
    const rows = data.offers || [];
    out.innerHTML = rows
      .map(
        (r) => `
        <div class="hub-compare-card ${r.isRecommended ? "winner" : ""}">
          <strong>${r.isRecommended ? "🏆 Mejor equilibrio: " : ""}${escHtml(r.title)}${r.company ? ` (${escHtml(r.company)})` : ""}</strong>
          <div>Índice Comodidad: <strong>${r.comfortScore}/100</strong></div>
          <div>Sueldo líquido: $${Number(r.netSalaryClp || 0).toLocaleString("es-CL")} CLP</div>
          <div>Traslado mensual: <strong>${r.monthlyCommuteHours} h/mes</strong></div>
          <div>Valor hora efectivo: <strong>$${Number(r.effectiveHourlyClp || 0).toLocaleString("es-CL")} CLP/h</strong></div>
        </div>`
      )
      .join("");
  }

  async function openCareerAiKit(offer) {
    const modal = $("#modal-career-ai");
    const titleEl = $("#career-ai-title");
    const status = $("#career-ai-status");
    const out = $("#career-ai-output");
    const copyBtn = $("#btn-career-ai-copy");
    if (!modal) return;
    if (titleEl) titleEl.textContent = `💬 Kit de Postulación · ${offer.title || ""}`;
    if (status) status.textContent = "Redactando mensajes personalizados con Multi-IA…";
    if (out) out.innerHTML = "";
    if (copyBtn) copyBtn.classList.add("hidden");
    _lastCareerAiPlainText = "";
    modal.classList.remove("hidden");
    try {
      const data = await postJson("/api/career/kit", {
        master: state.master,
        presetId: state.master.activePresetId,
        lang: getActiveLang(),
        settings: currentAiSelection(),
        offer,
      });
      _lastCareerAiPlainText = data.plainTextSummary || "";
      if (status) status.textContent = `Kit listo (${data.model || "Multi-IA"}).`;
      if (out) {
        out.innerHTML = `
          <div class="job-adapt-block"><h4>Mensaje para LinkedIn / Correo</h4><div>${escHtml(data.recruiterMessage || "")}</div></div>
          <div class="job-adapt-block"><h4>Respuesta "¿Por qué postulas aquí?"</h4><div>${escHtml(data.whyCompanyAnswer || "")}</div></div>
          <div class="job-adapt-block"><h4>Guía de pretensión de renta (CLP)</h4><div>${escHtml(data.salaryRangeTip || "")}</div></div>
        `;
      }
      if (copyBtn && _lastCareerAiPlainText) copyBtn.classList.remove("hidden");
    } catch (err) {
      if (status) status.textContent = "";
      if (out) out.innerHTML = `<div class="audit-check fail"><strong>Error</strong><span>${escHtml(err.message)}</span></div>`;
    }
  }

  async function openCareerAiInterview(offer) {
    const modal = $("#modal-career-ai");
    const titleEl = $("#career-ai-title");
    const status = $("#career-ai-status");
    const out = $("#career-ai-output");
    const copyBtn = $("#btn-career-ai-copy");
    if (!modal) return;
    if (titleEl) titleEl.textContent = `🎤 Preparador de Entrevista · ${offer.title || ""}`;
    if (status) status.textContent = "Generando preguntas probables y estrategia STAR con Multi-IA…";
    if (out) out.innerHTML = "";
    if (copyBtn) copyBtn.classList.add("hidden");
    _lastCareerAiPlainText = "";
    modal.classList.remove("hidden");
    try {
      const data = await postJson("/api/career/interview-prep", {
        master: state.master,
        presetId: state.master.activePresetId,
        lang: getActiveLang(),
        settings: currentAiSelection(),
        offer,
      });
      const tech = (data.technicalQuestions || []).map((q) => `<li><strong>${escHtml(q.question)}</strong><div class="muted-small">${escHtml(q.howToAnswer)}</div></li>`).join("");
      const star = (data.behavioralStarQuestions || []).map((q) => `<li><strong>${escHtml(q.question)}</strong><div class="muted-small">${escHtml(q.starHint)}</div></li>`).join("");
      const weak = (data.potentialWeaknesses || []).map((w) => `<li>${escHtml(w)}</li>`).join("");
      const ask = (data.questionsToAsk || []).map((q) => `<li>${escHtml(q)}</li>`).join("");
      _lastCareerAiPlainText = [
        "PREGUNTAS TÉCNICAS:\n" + (data.technicalQuestions || []).map((q) => `- ${q.question}\n  ${q.howToAnswer}`).join("\n"),
        "\nPREGUNTAS STAR:\n" + (data.behavioralStarQuestions || []).map((q) => `- ${q.question}\n  ${q.starHint}`).join("\n"),
      ].join("\n");
      if (status) status.textContent = `Guía de entrevista lista (${data.model || "Multi-IA"}).`;
      if (out) {
        out.innerHTML = `
          ${tech ? `<div class="job-adapt-block"><h4>Preguntas técnicas probables</h4><ul class="suggest-list">${tech}</ul></div>` : ""}
          ${star ? `<div class="job-adapt-block"><h4>Preguntas conductuales (STAR)</h4><ul class="suggest-list">${star}</ul></div>` : ""}
          ${weak ? `<div class="job-adapt-block"><h4>Puntos débiles que podrían consultar</h4><ul class="suggest-list">${weak}</ul></div>` : ""}
          ${ask ? `<div class="job-adapt-block"><h4>Preguntas inteligentes para hacer tú</h4><ul class="suggest-list">${ask}</ul></div>` : ""}
        `;
      }
      if (copyBtn && _lastCareerAiPlainText) copyBtn.classList.remove("hidden");
    } catch (err) {
      if (status) status.textContent = "";
      if (out) out.innerHTML = `<div class="audit-check fail"><strong>Error</strong><span>${escHtml(err.message)}</span></div>`;
    }
  }

  function bindCareerHubEvents() {
    $$(".hub-tab-btn").forEach((b) => {
      b.onclick = () => activateCareerHubTab(b.dataset.hubTab);
    });
    $$("[data-crm-filter]").forEach((b) => {
      b.onclick = () => {
        $$("[data-crm-filter]").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        _crmFilterStatus = b.dataset.crmFilter || "all";
        if (_careerHubSummary) renderCareerHubCrm(_careerHubSummary);
      };
    });
    if ($("#btn-hub-save-goal")) {
      $("#btn-hub-save-goal").onclick = async () => {
        const g = Number($("#inp-hub-daily-goal")?.value || 10);
        const data = await postJson("/api/applications/goal", { dailyGoal: g });
        _careerHubSummary = data;
        renderCareerHubCrm(data);
        showToast(`Meta diaria fijada en ${data.dailyGoal} postulaciones.`);
      };
    }
    if ($("#btn-hub-toggle-add")) {
      $("#btn-hub-toggle-add").onclick = () => {
        $("#hub-add-form")?.classList.toggle("hidden");
      };
    }
    if ($("#btn-crm-save-new")) {
      $("#btn-crm-save-new").onclick = async () => {
        const title = ($("#inp-crm-title")?.value || "").trim();
        const company = ($("#inp-crm-company")?.value || "").trim();
        if (!title) {
          showToast("Ingresa al menos el cargo.", true);
          return;
        }
        const data = await saveJobToCrm(
          {
            title,
            company: company || "Empresa no indicada",
            portal: ($("#inp-crm-portal")?.value || "Manual").trim(),
            url: ($("#inp-crm-url")?.value || "").trim(),
          },
          ($("#sel-crm-status")?.value || "applied")
        );
        if ($("#inp-crm-title")) $("#inp-crm-title").value = "";
        if ($("#inp-crm-company")) $("#inp-crm-company").value = "";
        if ($("#inp-crm-url")) $("#inp-crm-url").value = "";
        $("#hub-add-form")?.classList.add("hidden");
        renderCareerHubCrm(data);
      };
    }
    if ($("#btn-boards-apply-kw")) $("#btn-boards-apply-kw").onclick = loadCorporateBoards;
    if ($("#btn-boards-from-cv")) {
      $("#btn-boards-from-cv").onclick = () => {
        const hl = ((state.master && state.master.personal && state.master.personal.headline) || "").split(/[|•·/,-]/)[0].trim();
        if ($("#inp-boards-kw")) $("#inp-boards-kw").value = hl;
        loadCorporateBoards();
      };
    }
    if ($("#btn-radar-run")) $("#btn-radar-run").onclick = runRadarScan;
    if ($("#btn-compare-add-row")) {
      $("#btn-compare-add-row").onclick = () => {
        if (_compareRows.length < 4) {
          _compareRows.push({ title: `Opción ${String.fromCharCode(65 + _compareRows.length)}`, company: "", netSalaryClp: 1000000, travelMinOneWay: 30, modality: "presencial", benefitsScore: 3 });
          renderCompareRows();
        }
      };
    }
    if ($("#btn-compare-load-crm")) {
      $("#btn-compare-load-crm").onclick = () => {
        const items = (_careerHubSummary && _careerHubSummary.items) || [];
        const candidates = items.filter((it) => it.status === "offer" || it.status === "interview").slice(0, 4);
        if (!candidates.length) {
          showToast("No tienes postulaciones en estado Entrevista u Oferta todavía.", true);
          return;
        }
        _compareRows = candidates.map((c) => ({
          title: c.title || "Oferta",
          company: c.company || "",
          netSalaryClp: 1000000,
          travelMinOneWay: 30,
          modality: (c.modality || "presencial").toLowerCase().includes("remoto") ? "remoto" : "presencial",
          benefitsScore: 3,
        }));
        renderCompareRows();
      };
    }
    if ($("#btn-compare-run")) $("#btn-compare-run").onclick = runOfferComparison;
    if ($("#btn-career-ai-copy")) {
      $("#btn-career-ai-copy").onclick = async () => {
        if (!_lastCareerAiPlainText) return;
        try {
          await navigator.clipboard.writeText(_lastCareerAiPlainText);
          showToast("Contenido copiado al portapapeles.");
        } catch (e) {}
      };
    }
  }

  async function openByokKeysModal() {
    const menu = $("#more-menu-popover");
    if (menu) menu.classList.add("hidden");
    const modal = $("#modal-byok-keys");
    const msg = $("#byok-status-msg");
    _byokClearedKeys = new Set();
    BYOK_KEY_NAMES.forEach((k) => {
      const inp = $(`#inp-byok-${k}`);
      if (inp) {
        inp.value = "";
        inp.placeholder = "Consultando estado…";
      }
    });
    if (msg) msg.textContent = "Cargando estado de claves locales…";
    if (modal) modal.classList.remove("hidden");
    try {
      const res = await fetch("/api/ai/keys");
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || "No se pudo consultar el estado.");
      const keys = data.keys || {};
      BYOK_KEY_NAMES.forEach((k) => {
        const inp = $(`#inp-byok-${k}`);
        const st = keys[k] || {};
        if (inp) {
          inp.placeholder = st.configured
            ? `Configurada (${st.masked}) · escribe para reemplazar`
            : "Sin configurar (pega aquí tu clave)";
        }
      });
      if (msg) msg.textContent = "Claves leídas de forma segura desde tu archivo .env local.";
    } catch (err) {
      if (msg) msg.textContent = err.message || "Error al consultar claves.";
    }
  }

  async function saveByokKeysForm() {
    const btn = $("#btn-byok-save");
    const msg = $("#byok-status-msg");
    const updates = {};
    BYOK_KEY_NAMES.forEach((k) => {
      const inp = $(`#inp-byok-${k}`);
      const val = inp ? inp.value.trim() : "";
      if (val) {
        updates[k] = val;
      } else if (_byokClearedKeys.has(k)) {
        updates[k] = "__CLEAR__";
      }
    });
    if (!Object.keys(updates).length) {
      if (msg) msg.textContent = "No hay cambios nuevos por guardar.";
      return;
    }
    if (btn) btn.disabled = true;
    if (msg) msg.textContent = "Guardando claves en tu equipo…";
    try {
      const data = await postJson("/api/ai/keys", { keys: updates });
      const keys = data.keys || {};
      _byokClearedKeys = new Set();
      BYOK_KEY_NAMES.forEach((k) => {
        const inp = $(`#inp-byok-${k}`);
        const st = keys[k] || {};
        if (inp) {
          inp.value = "";
          inp.placeholder = st.configured
            ? `Configurada (${st.masked}) · escribe para reemplazar`
            : "Sin configurar (pega aquí tu clave)";
        }
      });
      if (msg) msg.textContent = "✓ Claves guardadas localmente. Actualizando proveedores de IA…";
      showToast("Claves API guardadas de forma segura en tu equipo.");
      await fetchAiStatus(true);
      await loadGeminiModels(false);
      syncJobLockState();
    } catch (err) {
      if (msg) msg.textContent = err.message || "No se pudieron guardar las claves.";
      showToast(escHtml(err.message || "Error al guardar claves."), true);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function bindUpdateEvents() {
    const btnByok = $("#btn-open-byok-modal");
    if (btnByok) {
      btnByok.addEventListener("click", openByokKeysModal);
    }
    const btnByokSave = $("#btn-byok-save");
    if (btnByokSave) {
      btnByokSave.addEventListener("click", saveByokKeysForm);
    }
    $$(".byok-clear-btn").forEach((b) => {
      b.addEventListener("click", () => {
        const keyName = b.dataset.byokClear;
        if (!keyName) return;
        _byokClearedKeys.add(keyName);
        const inp = $(`#inp-byok-${keyName}`);
        if (inp) {
          inp.value = "";
          inp.placeholder = "Se eliminará al pulsar Guardar claves";
        }
      });
    });
    const btnDevCode = $("#btn-device-code");
    if (btnDevCode) {
      btnDevCode.addEventListener("click", openDeviceCodeModal);
    }
    const btnCopyDev = $("#btn-copy-device-code");
    if (btnCopyDev) {
      btnCopyDev.addEventListener("click", async () => {
        const code = ($("#device-code-value")?.textContent || "").trim();
        if (!code || code.includes("·") || code === "ERROR") return;
        try {
          await navigator.clipboard.writeText(code);
          showToast(`Código <strong>${escHtml(code)}</strong> copiado al portapapeles.`);
        } catch (e) {
          showToast(`Tu código de equipo es: <strong>${escHtml(code)}</strong>`);
        }
      });
    }
    const btnCheck = $("#btn-check-updates");
    if (btnCheck) {
      btnCheck.addEventListener("click", () => {
        const menu = $("#more-menu-popover");
        if (menu) menu.classList.add("hidden");
        checkForAppUpdates(true);
      });
    }
    const btnApply = $("#btn-update-apply");
    if (btnApply) {
      btnApply.addEventListener("click", applyAppUpdate);
    }
    const btnDismiss = $("#btn-update-dismiss");
    if (btnDismiss) {
      btnDismiss.addEventListener("click", () => {
        const card = $("#update-corner-card");
        if (card) card.classList.add("hidden");
        if (_latestUpdateInfo && _latestUpdateInfo.latestVersion) {
          try { sessionStorage.setItem("cvstudio.dismissedUpdate", _latestUpdateInfo.latestVersion); } catch (e) {}
        }
      });
    }
  }

  function bindExternalLinks() {
    // La ventana de escritorio corre sobre Edge/Chrome en modo --app; los enlaces
    // target="_blank" se abrirían en ese mismo motor en lugar del navegador por defecto
    // del sistema. Los delegamos al backend para que Windows use el navegador predeterminado.
    document.addEventListener("click", (ev) => {
      if (ev.defaultPrevented) return;
      const anchor = ev.target && ev.target.closest ? ev.target.closest('a[target="_blank"][href]') : null;
      if (!anchor) return;
      const href = (anchor.getAttribute("href") || "").trim();
      if (!/^https?:\/\//i.test(href)) return;
      ev.preventDefault();
      fetch("/api/open-url", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: href }),
      })
        .then((res) => {
          if (!res.ok) throw new Error("open-url failed");
        })
        .catch(() => {
          window.open(href, "_blank", "noopener,noreferrer");
        });
    });
  }

  function bindHoverTooltips() {
    const tipEl = $("#ui-hover-tooltip");
    if (!tipEl) return;
    let showTimer = null;
    let activeTarget = null;

    function hideTooltip() {
      if (showTimer) {
        clearTimeout(showTimer);
        showTimer = null;
      }
      activeTarget = null;
      tipEl.classList.remove("visible");
      tipEl.classList.add("hidden");
      tipEl.setAttribute("aria-hidden", "true");
    }

    function positionTooltip(target) {
      if (!target || !document.contains(target)) return;
      const text = (target.getAttribute("data-tip") || "").trim();
      if (!text) return;
      tipEl.textContent = text;
      tipEl.classList.remove("hidden", "visible");
      tipEl.style.left = "0px";
      tipEl.style.top = "0px";

      const rect = target.getBoundingClientRect();
      const tipRect = tipEl.getBoundingClientRect();
      const pad = 8;

      let left = rect.left + (rect.width - tipRect.width) / 2;
      left = Math.max(pad, Math.min(left, window.innerWidth - tipRect.width - pad));

      let top = rect.top - tipRect.height - 8;
      if (top < pad) {
        top = rect.bottom + 8;
      }
      if (top + tipRect.height > window.innerHeight - pad) {
        top = Math.max(pad, window.innerHeight - tipRect.height - pad);
      }

      tipEl.style.left = `${Math.round(left)}px`;
      tipEl.style.top = `${Math.round(top)}px`;
      tipEl.setAttribute("aria-hidden", "false");
      requestAnimationFrame(() => {
        if (activeTarget === target) {
          tipEl.classList.add("visible");
        }
      });
    }

    document.addEventListener("mouseover", (ev) => {
      const target = ev.target && ev.target.closest ? ev.target.closest("[data-tip]") : null;
      if (!target) {
        hideTooltip();
        return;
      }
      if (target === activeTarget) return;
      hideTooltip();
      activeTarget = target;
      showTimer = setTimeout(() => {
        if (activeTarget === target) {
          positionTooltip(target);
        }
      }, 420);
    });

    document.addEventListener("mouseout", (ev) => {
      if (!activeTarget) return;
      const related = ev.relatedTarget;
      if (related && activeTarget.contains && activeTarget.contains(related)) {
        return;
      }
      hideTooltip();
    });

    document.addEventListener("mousedown", hideTooltip);
    window.addEventListener("scroll", hideTooltip, true);
  }

  async function boot() {
    bindStaticEvents();
    bindUpdateEvents();
    bindCareerHubEvents();
    bindExternalLinks();
    bindHoverTooltips();
    try {
      const res = await fetch("/api/cv");
      const data = await res.json();
      state.master = data.master;
      state.photoInfo = data.photoInfo;
      state.photoDataUri = data.photoDataUri;
      state.qrSvg = data.qrSvg || "";
      state.backups = data.backups || [];
      if (window.CVRenderer && typeof window.CVRenderer.setInstalledFonts === "function" && Array.isArray(data.installedFonts)) {
        window.CVRenderer.setInstalledFonts(data.installedFonts);
      }
      if (!data.browserAvailable) {
        showToast("Advertencia: no se detectó Edge ni Chrome para exportar PDFs.", true);
      }
      if (data.storageWarning) {
        showToast(`<strong>Aviso de datos:</strong> ${escHtml(data.storageWarning)}`, true);
      }
      ensureMasterDefaults();
      const urlParams = new URLSearchParams(location.search);
      const themeOverride = urlParams.get("theme");
      applyUiPalette(uiPalettePref(), { silentSave: true });
      applyTheme(
        THEME_MODES.includes(themeOverride) ? themeOverride : themePref(),
        { silentSave: true }
      );
      renderAllEditors();
      refreshLivePreview();
      activateTabFromHash();
      fetchAiStatus(false);
      loadGeminiModels();
      setTimeout(() => checkForAppUpdates(false), 1200);
    } catch (err) {
      showToast("No se pudo cargar la configuración inicial del CV.", true);
      console.error(err);
    }
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
