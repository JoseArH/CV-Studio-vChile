/* ==========================================================================
   CV Studio — Shared DOM Measurement & 4-Level Adaptive Auto-Layout Engine
   Works synchronously in both Live Preview and Headless Chromium PDF Export.
   ========================================================================== */
(function (global) {
  "use strict";

  const PAGE_DIMS = {
    letter: { w: 816, h: 1054, padMainTop: 26, padMainBottom: 24, padSideTop: 22, padSideBottom: 20 },
    a4: { w: 794, h: 1121, padMainTop: 26, padMainBottom: 24, padSideTop: 22, padSideBottom: 20 },
  };

  /* ========================================================================
     CATÁLOGO DE PLANTILLAS DE PALETA Y TIPOGRAFÍAS DOMINANTES
     Fuente única para la vista previa, la galería de la UI y la exportación.
     Los colores viven en css/cv_print.css (clases palette-*), aquí solo el id
     y los textos de la tarjeta; cualquier id desconocido cae al valor seguro.
     ======================================================================== */
  const DEFAULT_PALETTE = "steel_cyan";
  const DEFAULT_FONT = "calibri";

  const PALETTES = [
    { id: "steel_cyan", name: "Acero & Corte Láser", blurb: "Navy profundo + cian láser. La firma original del CV Visual.", tag: "Original" },
    { id: "graphite_blue", name: "Grafito & Azul Técnico", blurb: "Grafito neutro con azul plano: sobriedad de ingeniería.", tag: "Industrial" },
    { id: "slate_amber", name: "Pizarra Industrial & Ámbar", blurb: "Pizarra con ámbar de señalética: alta visibilidad de taller.", tag: "Industrial" },
    { id: "forest_teal", name: "Bosque Técnico & Menta", blurb: "Verde profundo y menta para procesos, calidad y sustentabilidad.", tag: "Procesos" },
    { id: "burgundy_copper", name: "Burdeos & Cobre", blurb: "Vino y cobre: elegancia de oficina técnica y metales.", tag: "Premium" },
    { id: "midnight_violet", name: "Medianoche & Violeta", blurb: "Índigo nocturno y violeta para perfiles creativo-tecnológicos.", tag: "Creativo" },
    { id: "sand_terracotta", name: "Pergamino & Terracota", blurb: "Plantilla clara cálida, editorial y muy legible impresa.", tag: "Claro" },
    { id: "mono_graphite", name: "Monocromo Editorial", blurb: "Escala de grises pura: sobriedad máxima, cero distracciones.", tag: "Minimal" },
    { id: "ocean_deep", name: "Océano Profundo & Aqua", blurb: "Petróleo profundo y aqua: fresca, técnica y corporativa.", tag: "Corporativo" },
    { id: "rose_plum", name: "Rosa Palo & Ciruela", blurb: "Ciruela y rosa palo para diseño de producto, UX/UI y marca.", tag: "Creativo" },
    { id: "industrial_orange", name: "Acero & Naranja Señal", blurb: "Naranja de seguridad sobre acero: energía de planta y fabricación.", tag: "Industrial" },
    { id: "cobalt_gold", name: "Cobalto Real & Oro Viejo", blurb: "Azul cobalto profundo con acento dorado sobrio de perfil directivo.", tag: "Ejecutivo" },
    { id: "emerald_brass", name: "Esmeralda & Latón", blurb: "Verde esmeralda y latón cálido: presencia técnica distinguida.", tag: "Premium" },
    { id: "nordic_ice", name: "Nórdico Hielo & Pizarra", blurb: "Fondo azul hielo claro y tinta pizarra de estilo europeo limpio.", tag: "Claro" },
    { id: "espresso_cream", name: "Espresso & Crema", blurb: "Café espresso y crema arena: calidez arquitectónica sin estridencias.", tag: "Editorial" },
    { id: "charcoal_crimson", name: "Carbón & Carmesí Suizo", blurb: "Gris carbón mate y acento carmesí de escuela de diseño suiza.", tag: "Suizo" },
    { id: "olive_sage", name: "Oliva & Salvia Clara", blurb: "Salvia luminosa con verde oliva: serena, moderna y muy legible.", tag: "Claro" },
    { id: "navy_coral", name: "Marino & Coral Moderno", blurb: "Marino clásico equilibrado con acento coral contemporáneo.", tag: "Moderno" },
    { id: "teal_mustard", name: "Petróleo & Mostaza", blurb: "Verde petróleo y mostaza Dijon: contraste editorial con carácter.", tag: "Creativo" },
    { id: "pearl_indigo", name: "Perla & Índigo Ejecutivo", blurb: "Gris perla luminoso e índigo profundo para máxima ligereza visual.", tag: "Claro" },
  ];

  const FONTS = [
    {
      id: "calibri",
      name: "Calibri",
      family: "Calibri",
      rank: 1,
      group: "Sans",
      note: "Nº1 · estándar moderna de oficina, equilibrada y 100% compatible con ATS.",
    },
    {
      id: "arial",
      name: "Arial",
      family: "Arial",
      rank: 2,
      group: "Sans",
      note: "Nº2 · referencia universal en lectura automática ATS y multiplataforma.",
    },
    {
      id: "segoe",
      name: "Segoe UI",
      family: "Segoe UI",
      rank: 3,
      group: "Sans",
      note: "Nº3 · limpia, técnica y muy nítida en pantalla (tipografía nativa Windows).",
    },
    {
      id: "georgia",
      name: "Georgia",
      family: "Georgia",
      rank: 4,
      group: "Serif",
      note: "Nº4 · serif elegante diseñada para lectura digital de alta claridad.",
    },
    {
      id: "cambria",
      name: "Cambria",
      family: "Cambria",
      rank: 5,
      group: "Serif",
      note: "Nº5 · serif formal de proporciones estables para perfiles ejecutivos.",
    },
    {
      id: "garamond",
      name: "Garamond",
      family: "Garamond",
      rank: 6,
      group: "Serif",
      note: "Nº6 · serif clásica editorial de gran ahorro espacial (Office).",
    },
    {
      id: "times",
      name: "Times New Roman",
      family: "Times New Roman",
      rank: 7,
      group: "Serif",
      note: "Nº7 · estándar tradicional aceptado en sectores legales y académicos.",
    },
    {
      id: "verdana",
      name: "Verdana",
      family: "Verdana",
      rank: 8,
      group: "Sans",
      note: "Nº8 · trazos amplios de máxima legibilidad incluso en cuerpos compactos.",
    },
    {
      id: "trebuchet",
      name: "Trebuchet MS",
      family: "Trebuchet MS",
      rank: 9,
      group: "Sans",
      note: "Nº9 · sans humanista con carácter técnico para ingeniería y proyectos.",
    },
    {
      id: "tahoma",
      name: "Tahoma",
      family: "Tahoma",
      rank: 10,
      group: "Sans",
      note: "Nº10 · nítida y algo condensada, ideal para aprovechar espacio horizontal.",
    },
    {
      id: "palatino",
      name: "Palatino Linotype",
      family: "Palatino Linotype",
      rank: 11,
      group: "Serif",
      note: "Nº11 · serif distinguida de trazo abierto para liderazgo y consultoría.",
    },
    {
      id: "candara",
      name: "Candara",
      family: "Candara",
      rank: 12,
      group: "Sans",
      note: "Nº12 · sans orgánica contemporánea nativa de Windows con tono cálido.",
    },
    {
      id: "corbel",
      name: "Corbel",
      family: "Corbel",
      rank: 13,
      group: "Sans",
      note: "Nº13 · sans ligera de lectura ágil y números muy equilibrados.",
    },
    {
      id: "book_antiqua",
      name: "Book Antiqua",
      family: "Book Antiqua",
      rank: 14,
      group: "Serif",
      note: "Nº14 · serif clásica veneciana, alternativa refinada a Palatino (Office).",
    },
    {
      id: "century_gothic",
      name: "Century Gothic",
      family: "Century Gothic",
      rank: 15,
      group: "Sans",
      note: "Nº15 · geométrica moderna de gran presencia visual en diseño e industria.",
    },
    {
      id: "dubai",
      name: "Dubai",
      family: "Dubai",
      rank: 16,
      group: "Sans",
      note: "Nº16 · sans geométrica-humanista moderna nativa de Windows con trazos muy limpios.",
    },
    {
      id: "constantia",
      name: "Constantia",
      family: "Constantia",
      rank: 17,
      group: "Serif",
      note: "Nº17 · serif humanista de Office muy legible en texto corrido impreso y pantalla.",
    },
    {
      id: "franklin_gothic",
      name: "Franklin Gothic Medium",
      family: "Franklin Gothic Medium",
      rank: 18,
      group: "Sans",
      note: "Nº18 · grotesca editorial con gran presencia en encabezados y perfiles técnicos.",
    },
  ];

  const DEFAULT_TEMPLATE = "auto";
  const TEMPLATES = [
    {
      id: "auto",
      name: "Adaptativo (recomendado)",
      blurb: "Equilibra barra lateral o banner sin mover Estudios a la barra oscura.",
      tag: "Auto",
      kind: "auto",
    },
    {
      id: "sidebar_left",
      name: "Clásico lateral",
      blurb: "Barra lateral oscura a la izquierda con foto, contacto y habilidades.",
      tag: "Lateral",
      kind: "sidebar",
      side: "left",
    },
    {
      id: "sidebar_right",
      name: "Lateral derecho",
      blurb: "Espejo del clásico: contenido a la izquierda y barra lateral a la derecha.",
      tag: "Lateral",
      kind: "sidebar",
      side: "right",
    },
    {
      id: "sidebar_light",
      name: "Lateral nórdica clara",
      blurb: "Columna izquierda clara tintada con acentos definidos y bajo consumo de tinta.",
      tag: "Clara",
      kind: "sidebar",
      side: "left",
      lightSidebar: true,
    },
    {
      id: "banner",
      name: "Banner horizontal",
      blurb: "Cabecera oscura con foto a la izquierda y datos de contacto en línea.",
      tag: "Banner",
      kind: "banner",
      header: "banner",
    },
    {
      id: "banner_center",
      name: "Cabecera centrada",
      blurb: "Foto circular centrada, nombre y contacto centrados; cuerpo a todo ancho.",
      tag: "Banner",
      kind: "banner",
      header: "center",
    },
    {
      id: "band",
      name: "Banda editorial",
      blurb: "Banda de color a sangre con foto enmarcada y nombre destacado.",
      tag: "Banner",
      kind: "banner",
      header: "band",
    },
    {
      id: "header_photo_right",
      name: "Editorial clara",
      blurb: "Cabecera clara con la foto a la derecha y el nombre a la izquierda.",
      tag: "Clara",
      kind: "banner",
      header: "photo_right",
    },
    {
      id: "split_executive",
      name: "Ejecutivo 2 columnas",
      blurb: "Cabecera superior oscura + cuerpo 64/36 con panel derecho para skills y estudios.",
      tag: "Ejecutivo",
      kind: "top_split",
      header: "banner",
      splitVariant: "executive",
    },
    {
      id: "timeline_modern",
      name: "Línea de tiempo moderna",
      blurb: "Cabecera luminosa con franja superior y experiencia sobre eje cronológico.",
      tag: "Timeline",
      kind: "banner",
      header: "timeline",
    },
    {
      id: "modular_cards",
      name: "Modular técnico (CAD)",
      blurb: "Cajetín de plano industrial arriba y secciones en tarjetas técnicas enmarcadas.",
      tag: "Técnico",
      kind: "banner",
      header: "blueprint",
      defaultSkillStyle: "segments",
    },
    {
      id: "compact_two_col",
      name: "Compacto 2 columnas",
      blurb: "Cabecera compacta + 2 columnas 57/43: experiencia y estudios a la izquierda; proyectos y skills a la derecha.",
      tag: "Denso",
      kind: "top_split",
      header: "banner",
      splitVariant: "compact_two_col",
    },
    {
      id: "swiss_minimal",
      name: "Suiza Minimal",
      blurb: "Cabecera limpia con foto compacta a la derecha y grilla asimétrica 34/66 sobre blanco.",
      tag: "Minimal",
      kind: "top_split",
      header: "swiss",
      splitVariant: "swiss_minimal",
    },
    {
      id: "executive_ribbon",
      name: "Cinta Ejecutiva",
      blurb: "Cabecera luminosa con cinta vertical de marca a la izquierda y cuerpo editorial ancho.",
      tag: "Ejecutivo",
      kind: "banner",
      header: "ribbon",
    },
  ];

  const DEFAULT_ATS_TEMPLATE = "ats_classic";
  const ATS_TEMPLATES = [
    {
      id: "ats_classic",
      name: "Clásico Lineal",
      blurb: "Estándar limpio, línea divisoria fina y jerarquía directa 100% parseable.",
      tag: "Estándar",
    },
    {
      id: "ats_harvard",
      name: "Harvard / Académico",
      blurb: "Cabecera centrada en mayúsculas, subtítulos en cursiva y divisores sólidos.",
      tag: "Clásico",
    },
    {
      id: "ats_modern",
      name: "Moderno Minimal",
      blurb: "Franja superior sobria y títulos con acento lateral en gris sutil.",
      tag: "Moderno",
    },
    {
      id: "ats_executive",
      name: "Ejecutivo Formal",
      blurb: "Márgenes amplios, doble filete de sección y separación clara cargo-empresa.",
      tag: "Ejecutivo",
    },
    {
      id: "ats_compact",
      name: "Compacto Denso",
      blurb: "Márgenes y espaciado optimizados para condensar perfiles extensos en 1 página.",
      tag: "Denso",
    },
    {
      id: "ats_latex_icons",
      name: "LaTeX Académico + Iconos",
      blurb: "Nombre centrado, iconos monocromos de contacto, divisores finos y viñetas ◦.",
      tag: "Académico",
    },
    {
      id: "ats_two_col_sidebar",
      name: "ATS 2 Columnas (30/70)",
      blurb: "Columna izquierda monocroma para skills y estudios; derecha para experiencia.",
      tag: "2 Col.",
    },
    {
      id: "ats_two_col_balanced",
      name: "ATS 2 Columnas (62/38)",
      blurb: "Experiencia y proyectos a la izquierda; habilidades y formación a la derecha.",
      tag: "2 Col.",
    },
    {
      id: "ats_swiss_dates",
      name: "Europeo (Fechas Izq.)",
      blurb: "Fechas alineadas en columna izquierda fija y contenido en eje vertical único.",
      tag: "Europeo",
    },
    {
      id: "ats_tech_inline",
      name: "Técnico / Ingeniería",
      blurb: "Cabecera partida (título izq. / contacto der.) y secciones con acento sobrio.",
      tag: "Técnico",
    },
  ];

  const PALETTE_IDS = new Set(PALETTES.map((p) => p.id));
  const FONT_IDS = new Set(FONTS.map((f) => f.id));
  const TEMPLATE_IDS = new Set(TEMPLATES.map((t) => t.id));
  const ATS_TEMPLATE_IDS = new Set(ATS_TEMPLATES.map((t) => t.id));
  const FONT_SCALE_IDS = new Set(["compact", "recommended", "large"]);
  const SIDE_MARGIN_IDS = new Set(["recommended", "wide", "extra_wide"]);

  function safeFontScale(id) {
    const v = String(id || "");
    return FONT_SCALE_IDS.has(v) ? v : "recommended";
  }

  function safeSideMargin(id) {
    const v = String(id || "");
    return SIDE_MARGIN_IDS.has(v) ? v : "recommended";
  }

  function safePalette(id) {
    const v = String(id || "");
    return PALETTE_IDS.has(v) ? v : DEFAULT_PALETTE;
  }

  function safeFont(id) {
    const v = String(id || "");
    return FONT_IDS.has(v) ? v : DEFAULT_FONT;
  }

  function safeTemplate(id) {
    const v = String(id || "");
    return TEMPLATE_IDS.has(v) ? v : DEFAULT_TEMPLATE;
  }

  function safeAtsTemplate(id) {
    const v = String(id || "");
    return ATS_TEMPLATE_IDS.has(v) ? v : DEFAULT_ATS_TEMPLATE;
  }

  function templateDef(id) {
    const safe = safeTemplate(id);
    return TEMPLATES.find((t) => t.id === safe) || TEMPLATES[0];
  }

  function atsTemplateDef(id) {
    const safe = safeAtsTemplate(id);
    return ATS_TEMPLATES.find((t) => t.id === safe) || ATS_TEMPLATES[0];
  }

  function sheetTokens(className, props) {
    if (!document || !document.body) return {};
    const host = document.createElement("div");
    host.className = `cv-sheet-root ${className}`;
    host.setAttribute("aria-hidden", "true");
    host.style.cssText =
      "position:fixed;left:-99999px;top:0;width:10px;height:10px;visibility:hidden;pointer-events:none;";
    document.body.appendChild(host);
    try {
      const cs = getComputedStyle(host);
      const out = {};
      for (const p of props) out[p] = (cs.getPropertyValue(p) || "").trim();
      return out;
    } finally {
      host.remove();
    }
  }

  function paletteSwatch(id) {
    const t = sheetTokens(`palette-${safePalette(id)}`, [
      "--cv-cyan",
      "--cv-cyan-dark",
      "--cv-navy",
      "--cv-bg-light",
      "--cv-side-fg",
      "--cv-border",
      "--cv-side-soft",
    ]);
    return {
      accent: t["--cv-cyan"] || "#38BDF8",
      accentDark: t["--cv-cyan-dark"] || "#0284C7",
      brand: t["--cv-navy"] || "#1E293B",
      bgLight: t["--cv-bg-light"] || "#F1F5F9",
      sideFg: t["--cv-side-fg"] || "#FFFFFF",
      border: t["--cv-border"] || "#CBD5E1",
      sideSoft: t["--cv-side-soft"] || "#CBD5E1",
    };
  }

  function fontStack(id) {
    const t = sheetTokens(`font-${safeFont(id)}`, ["--cv-font"]);
    return t["--cv-font"] || "";
  }

  const _FONT_AVAILABILITY = {};
  let _BACKEND_INSTALLED_FONTS = null;

  function setInstalledFonts(list) {
    if (Array.isArray(list) && list.length) {
      _BACKEND_INSTALLED_FONTS = new Set(list.map((id) => String(id)));
    } else {
      _BACKEND_INSTALLED_FONTS = null;
    }
  }

  function fontAvailable(id) {
    const safe = safeFont(id);
    if (_BACKEND_INSTALLED_FONTS) {
      return _BACKEND_INSTALLED_FONTS.has(safe);
    }
    if (Object.prototype.hasOwnProperty.call(_FONT_AVAILABILITY, safe)) {
      return _FONT_AVAILABILITY[safe];
    }
    const font = FONTS.find((f) => f.id === safe);
    if (!font || !document || !document.body) return true;
    let available = true;
    try {
      const canvas = document.createElement("canvas").getContext("2d");
      if (canvas) {
        const probe = "mmmmmmmmmmlliWW@#ñÁÉ0123456789";
        const baseline = {};
        ["monospace", "serif", "sans-serif"].forEach((generic) => {
          canvas.font = `72px ${generic}`;
          baseline[generic] = canvas.measureText(probe).width;
        });
        available = ["monospace", "serif", "sans-serif"].some((generic) => {
          canvas.font = `72px "${font.family}", ${generic}`;
          return Math.abs(canvas.measureText(probe).width - baseline[generic]) > 0.5;
        });
      }
    } catch (err) {
      available = true;
    }
    _FONT_AVAILABILITY[safe] = available;
    return available;
  }


  const I18N = {
    es: {
      profile: "Perfil Profesional",
      contact: "Contacto",
      phone: "Teléfono",
      email: "Correo",
      location: "Ubicación",
      linkedin: "LinkedIn",
      website: "Portafolio / Web",
      techSkills: "Competencias Técnicas",
      softAndLang: "Aptitudes e Idiomas",
      atsSkillsTitle: "Habilidades Técnicas y Competencias",
      pageWord: "Página",
      ofWord: "de",
    },
    en: {
      profile: "Professional Summary",
      contact: "Contact",
      phone: "Phone",
      email: "Email",
      location: "Location",
      linkedin: "LinkedIn",
      website: "Portfolio / Web",
      techSkills: "Technical Skills",
      softAndLang: "Competencies & Languages",
      atsSkillsTitle: "Technical Skills & Competencies",
      pageWord: "Page",
      ofWord: "of",
    },
    pt: {
      profile: "Perfil Profissional",
      contact: "Contato",
      phone: "Telefone",
      email: "E-mail",
      location: "Localização",
      linkedin: "LinkedIn",
      website: "Portfólio / Web",
      techSkills: "Competências Técnicas",
      softAndLang: "Competências e Idiomas",
      atsSkillsTitle: "Habilidades Técnicas e Competências",
      pageWord: "Página",
      ofWord: "de",
    },
  };

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeUrl(raw) {
    const s = String(raw || "").trim();
    if (!s) return "";
    if (/^(https?:\/\/|mailto:|tel:)/i.test(s)) return s;
    return "https://" + s;
  }

  function telHref(phone) {
    const cleaned = String(phone || "").replace(/[^\d+]/g, "");
    return cleaned ? "tel:" + cleaned : "";
  }

  function formatDisplayUrl(url) {
    return String(url || "").trim();
  }

  function getLabels(lang) {
    const k = (lang || "es").toLowerCase();
    return I18N[k] || I18N.es;
  }

  function createMeasureHost(paperSize, palette, density, fontFamily, templateId, atsTemplateId, fontScale, sideMargin) {
    const dims = PAGE_DIMS[paperSize === "a4" ? "a4" : "letter"];
    const fScale = safeFontScale(fontScale);
    const sMargin = safeSideMargin(sideMargin);
    const widthDelta = sMargin === "extra_wide" ? -38 : sMargin === "wide" ? -20 : 0;
    const host = document.createElement("div");
    const atsCls = atsTemplateId ? ` ats-tpl-${safeAtsTemplate(atsTemplateId)}` : "";
    host.className = `cv-sheet-root cv-measure-host palette-${safePalette(palette)} font-${safeFont(fontFamily)} template-${safeTemplate(templateId)}${atsCls} fontscale-${fScale} margin-${sMargin}`;
    const page = document.createElement("div");
    page.className = `cv-page cv-measure-box ${paperSize === "a4" ? "paper-a4" : ""} density-${density || "balanced"}`;
    page.style.width = dims.w + "px";
    host.appendChild(page);
    document.body.appendChild(host);
    return {
      host,
      box: page,
      dims,
      measureHtml(html, innerWidthPx, extraClass) {
        const w = Math.max(180, innerWidthPx + widthDelta);
        page.innerHTML = `<div class="cv-measure-box ${extraClass || ""}" style="width:${w}px;">${html}</div>`;
        return page.firstElementChild.getBoundingClientRect().height;
      },
      destroy() {
        if (host.parentNode) host.parentNode.removeChild(host);
      },
    };
  }

  function groupSkillsByCategory(skills) {
    const groups = [];
    const map = new Map();
    for (const sk of skills) {
      const cat = sk.category || "General";
      if (!map.has(cat)) {
        const entry = { category: cat, items: [] };
        map.set(cat, entry);
        groups.push(entry);
      }
      map.get(cat).items.push(sk);
    }
    return groups;
  }

  function resolveSkillStyle(visualSkills, requested) {
    if (requested && requested !== "auto") return requested;
    const count = visualSkills.length;
    if (count <= 10) return "bars";
    if (count <= 15) return "segments";
    return "chips";
  }

  function resolveEduCols(itemCount, requested, zone) {
    if (zone === "sidebar") return 1;
    if (requested === 1 || requested === "1") return 1;
    if (requested === 2 || requested === "2") return 2;
    if (zone === "banner") return itemCount >= 2 ? 2 : 1;
    return itemCount >= 5 ? 2 : 1;
  }

  function renderSkillListHtml(skills, style, opts) {
    const { darkBg = true } = opts || {};
    if (!skills.length) return "";
    if (style === "chips") {
      const grouped = groupSkillsByCategory(skills);
      return `<div class="${darkBg ? "" : "cv-main-chips"}">${grouped
        .map(
          (g) => `
        <div class="cv-chips-group">
          <div class="cv-chips-cat">${esc(g.category)}</div>
          <div class="cv-chips-wrap">
            ${g.items.map((sk) => `<span class="cv-chip">${esc(sk.name)}</span>`).join("")}
          </div>
        </div>`
        )
        .join("")}</div>`;
    }

    const wrapClass = darkBg ? "" : "cv-main-skills-grid";
    const itemsHtml = skills
      .map((sk) => {
        const pct = Math.max(0, Math.min(100, Number(sk.level || 0)));
        const isSoft = sk.group !== "technical";
        if (style === "levels") {
          const badge = sk.levelLabel || `${pct}%`;
          return `
            <div class="cv-skill-level-item">
              <span class="cv-skill-name">${esc(sk.name)}</span>
              <span class="cv-level-badge">${esc(badge)}</span>
            </div>`;
        }
        if (style === "segments") {
          const filled = Math.max(1, Math.min(5, Math.round(pct / 20)));
          const segs = Array.from({ length: 5 }, (_, i) =>
            `<span class="cv-seg ${i < filled ? "filled" : ""} ${isSoft ? "is-soft" : ""}"></span>`
          ).join("");
          const metaTxt = sk.group === "language" && sk.levelLabel ? sk.levelLabel.split("—")[0].trim() : `${pct}%`;
          return `
            <div class="cv-skill-bar-item">
              <div class="cv-skill-row">
                <span class="cv-skill-name">${esc(sk.name)}</span>
                <span class="cv-skill-meta">${esc(metaTxt)}</span>
              </div>
              <div class="cv-skill-segments">${segs}</div>
            </div>`;
        }
        // Default: "bars"
        return `
          <div class="cv-skill-bar-item">
            <div class="cv-skill-row">
              <span class="cv-skill-name">${esc(sk.name)}</span>
              <span class="cv-skill-meta">${pct}%</span>
            </div>
            <div class="cv-skill-track">
              <div class="cv-skill-fill ${isSoft ? "is-soft" : ""}" style="width:${Math.max(8, pct)}%"></div>
            </div>
          </div>`;
      })
      .join("");

    return wrapClass ? `<div class="${wrapClass}">${itemsHtml}</div>` : itemsHtml;
  }

  function renderVisualItemHtml(secType, item, inSidebar) {
    if (inSidebar && (secType === "education" || secType === "certifications")) {
      return `
        <div class="cv-side-edu-item">
          <div class="cv-side-edu-title">${esc(item.title)}</div>
          ${item.subtitle ? `<div class="cv-side-edu-sub">${esc(item.subtitle)}</div>` : ""}
          ${item.dates ? `<div class="cv-side-edu-date">${esc(item.dates)}</div>` : ""}
        </div>`;
    }

    const bulletsHtml =
      item.bullets && item.bullets.length
        ? `<ul class="cv-bullets">${item.bullets.map((b) => `<li><span class="cv-bul-mark">▪</span>${esc(b)}</li>`).join("")}</ul>`
        : "";
    const tagsHtml =
      item.tags && item.tags.length && secType === "projects"
        ? `<div class="cv-tags-row">${item.tags.map((t) => `<span class="cv-tag-pill">${esc(t)}</span>`).join("")}</div>`
        : "";
    const linkHtml = item.url
      ? `<a class="cv-item-link" href="${esc(safeUrl(item.url))}" target="_blank" rel="noopener">${esc(item.url.replace(/^https?:\/\//, ""))}</a>`
      : "";

    if (secType === "projects") {
      const subParts = [item.subtitle, item.dates].filter(Boolean).join("  •  ");
      return `
        <div class="cv-project-card">
          <div class="cv-item-title">${esc(item.title)}${linkHtml}</div>
          ${subParts ? `<div class="cv-item-sub">${esc(subParts)}</div>` : ""}
          ${bulletsHtml}
          ${tagsHtml}
        </div>`;
    }

    if (secType === "education" || secType === "certifications") {
      return `
        <div class="cv-edu-item">
          <div>
            <div class="cv-edu-title">${esc(item.title)}${linkHtml}</div>
            ${item.subtitle ? `<div class="cv-edu-inst">${esc(item.subtitle)}</div>` : ""}
          </div>
          ${item.dates ? `<div class="cv-item-date">${esc(item.dates)}</div>` : ""}
        </div>`;
    }

    return `
      <div class="cv-item">
        <div class="cv-item-top">
          <div class="cv-item-title">${esc(item.title)}${linkHtml}</div>
          ${item.dates ? `<div class="cv-item-date">${esc(item.dates)}</div>` : ""}
        </div>
        ${item.subtitle ? `<div class="cv-item-sub">${esc(item.subtitle)}${item.location ? " · " + esc(item.location) : ""}</div>` : ""}
        ${bulletsHtml}
      </div>`;
  }

  function renderSectionHeaderHtml(title) {
    return `<div class="cv-sec-header"><h2 class="cv-sec-title">${esc(title)}</h2></div>`;
  }

  function renderSidebarPhotoHtml(photo, photoDataUri) {
    if (!photo || photo.enabled === false || !photoDataUri) return "";
    const shape = photo.shape || "square";
    return `<div class="cv-photo-wrap"><img class="cv-photo-img shape-${esc(shape)}" src="${photoDataUri}" alt="Foto"></div>`;
  }

  function renderSidebarContactHtml(personal, L) {
    const rows = [
      { label: L.phone, val: personal.phone, href: telHref(personal.phone) },
      { label: L.email, val: personal.email, href: personal.email ? `mailto:${personal.email.trim()}` : "" },
      { label: L.location, val: personal.location, href: "" },
      { label: L.linkedin, val: personal.linkedin, href: safeUrl(personal.linkedin) },
      { label: L.website, val: personal.website, href: safeUrl(personal.website) },
    ].filter((r) => r.val && String(r.val).trim());

    if (!rows.length) return "";
    return `
      <div class="cv-side-block">
        <h3 class="cv-side-title">${esc(L.contact)}</h3>
        ${rows
          .map(
            (r) => `
          <div class="cv-contact-item">
            <span class="cv-contact-label">${esc(r.label)}</span>
            ${
              r.href
                ? `<a class="cv-contact-val" href="${esc(r.href)}">${esc(r.val)}</a>`
                : `<span class="cv-contact-val">${esc(r.val)}</span>`
            }
          </div>`
          )
          .join("")}
      </div>`;
  }

  function renderSidebarQrHtml(qr, qrSvg) {
    if (!qr || !qr.enabled || !qrSvg) return "";
    const href = safeUrl(qr.url);
    return `
      <div class="cv-qr-side">
        <a class="cv-qr-plate" href="${esc(href)}">${qrSvg}</a>
        <div class="cv-qr-caption">
          <strong>${esc(qr.label || "Portafolio / LinkedIn")}</strong>
          <span>${esc(formatDisplayUrl(qr.url))}</span>
        </div>
      </div>`;
  }

  function renderMainHeaderHtml(personal) {
    return `
      <header class="cv-vis-header">
        <h1 class="cv-vis-name">${esc(personal.fullName)}</h1>
        ${personal.headline ? `<p class="cv-vis-headline">${esc(personal.headline)}</p>` : ""}
      </header>`;
  }

  function renderBannerHeaderHtml(personal, photo, photoDataUri, qr, qrSvg, variant) {
    const headerVariant = variant || "banner";
    const photoEl =
      photo && photo.enabled !== false && photoDataUri
        ? `<img class="cv-banner-photo shape-${esc(photo.shape || "square")}" src="${photoDataUri}" alt="Foto">`
        : "";
    const contactChips = [
      personal.location ? `<span>${esc(personal.location)}</span>` : "",
      personal.phone ? `<a href="${esc(telHref(personal.phone))}">${esc(personal.phone)}</a>` : "",
      personal.email ? `<a href="mailto:${esc(personal.email.trim())}">${esc(personal.email)}</a>` : "",
      personal.linkedin ? `<a href="${esc(safeUrl(personal.linkedin))}">${esc(personal.linkedin)}</a>` : "",
      personal.website ? `<a href="${esc(safeUrl(personal.website))}">${esc(personal.website)}</a>` : "",
    ].filter(Boolean);

    const qrEl =
      qr && qr.enabled && qrSvg
        ? `<a class="cv-qr-plate" href="${esc(safeUrl(qr.url))}" title="${esc(qr.label || "")}">${qrSvg}</a>`
        : "";

    if (headerVariant === "timeline") {
      const tlPills = [
        personal.location ? `<span class="cv-tl-contact-pill">${esc(personal.location)}</span>` : "",
        personal.phone ? `<a class="cv-tl-contact-pill" href="${esc(telHref(personal.phone))}">${esc(personal.phone)}</a>` : "",
        personal.email ? `<a class="cv-tl-contact-pill" href="mailto:${esc(personal.email.trim())}">${esc(personal.email)}</a>` : "",
        personal.linkedin ? `<a class="cv-tl-contact-pill" href="${esc(safeUrl(personal.linkedin))}">${esc(personal.linkedin)}</a>` : "",
        personal.website ? `<a class="cv-tl-contact-pill" href="${esc(safeUrl(personal.website))}">${esc(personal.website)}</a>` : "",
      ].filter(Boolean);
      return `
        <header class="cv-timeline-header">
          ${photoEl ? photoEl.replace("cv-banner-photo", "cv-timeline-photo") : ""}
          <div class="cv-timeline-meta">
            <h1 class="cv-timeline-name">${esc(personal.fullName)}</h1>
            ${personal.headline ? `<p class="cv-timeline-headline">${esc(personal.headline)}</p>` : ""}
            <div class="cv-timeline-contacts">${tlPills.join("")}</div>
          </div>
          ${qrEl}
        </header>`;
    }

    if (headerVariant === "blueprint") {
      const bpCells = [
        { lbl: "Ubicación", val: personal.location || "—", href: "" },
        { lbl: "Teléfono", val: personal.phone || "—", href: telHref(personal.phone) },
        { lbl: "Correo", val: personal.email || "—", href: personal.email ? `mailto:${personal.email.trim()}` : "" },
        { lbl: "Perfil", val: ((personal.linkedin || personal.website || "—") + "").replace(/^https?:\/\//i, ""), href: safeUrl(personal.linkedin || personal.website) },
      ];
      return `
        <header class="cv-blueprint-header">
          ${photoEl ? `<div class="cv-bp-photo-cell">${photoEl.replace("cv-banner-photo", "cv-bp-photo")}</div>` : ""}
          <div class="cv-bp-title-cell">
            <div class="cv-bp-kicker">FICHA TÉCNICA PROFESIONAL · CURRÍCULUM VITAE</div>
            <h1 class="cv-bp-name">${esc(personal.fullName)}</h1>
            ${personal.headline ? `<p class="cv-bp-headline">${esc(personal.headline)}</p>` : ""}
          </div>
          <div class="cv-bp-meta-grid">
            ${bpCells
              .map(
                (c) => `
              <div class="cv-bp-meta-cell">
                <span class="cv-bp-meta-lbl">${esc(c.lbl)}</span>
                ${
                  c.href
                    ? `<a class="cv-bp-meta-val" href="${esc(c.href)}">${esc(c.val)}</a>`
                    : `<span class="cv-bp-meta-val">${esc(c.val)}</span>`
                }
              </div>`
              )
              .join("")}
          </div>
          ${qrEl ? `<div class="cv-blueprint-qr">${qrEl}</div>` : ""}
        </header>`;
    }

    if (headerVariant === "photo_right") {
      return `
        <header class="cv-photo-header">
          <div class="cv-photo-header-meta">
            <h1 class="cv-photo-header-name">${esc(personal.fullName)}</h1>
            ${personal.headline ? `<p class="cv-photo-header-headline">${esc(personal.headline)}</p>` : ""}
            <div class="cv-photo-header-contacts">${contactChips.join("<span>•</span>")}</div>
          </div>
          ${photoEl ? photoEl.replace("cv-banner-photo", "cv-photo-header-img") : ""}
          ${qrEl}
        </header>`;
    }

    if (headerVariant === "swiss") {
      return `
        <header class="cv-swiss-header">
          <div class="cv-swiss-meta">
            <h1 class="cv-swiss-name">${esc(personal.fullName)}</h1>
            ${personal.headline ? `<p class="cv-swiss-headline">${esc(personal.headline)}</p>` : ""}
            <div class="cv-swiss-contacts">${contactChips.join("<span>·</span>")}</div>
          </div>
          ${photoEl ? photoEl.replace("cv-banner-photo", "cv-swiss-photo") : ""}
          ${qrEl}
        </header>`;
    }

    if (headerVariant === "ribbon") {
      return `
        <header class="cv-ribbon-header">
          ${photoEl ? photoEl.replace("cv-banner-photo", "cv-ribbon-photo") : ""}
          <div class="cv-ribbon-meta">
            <h1 class="cv-ribbon-name">${esc(personal.fullName)}</h1>
            ${personal.headline ? `<p class="cv-ribbon-headline">${esc(personal.headline)}</p>` : ""}
            <div class="cv-ribbon-contacts">${contactChips.join("<span>•</span>")}</div>
          </div>
          ${qrEl}
        </header>`;
    }

    const headerClass =
      headerVariant === "center"
        ? "cv-banner-header cv-header-center"
        : headerVariant === "band"
        ? "cv-banner-header cv-header-band"
        : "cv-banner-header";

    return `
      <header class="${headerClass}">
        ${photoEl}
        <div class="cv-banner-meta">
          <h1 class="cv-banner-name">${esc(personal.fullName)}</h1>
          ${personal.headline ? `<p class="cv-banner-headline">${esc(personal.headline)}</p>` : ""}
          <div class="cv-banner-contacts">${contactChips.join("<span>•</span>")}</div>
        </div>
        ${qrEl}
      </header>`;
  }

  /* ========================================================================
     BUILD ATOMIC FLOW UNITS & MEASURE / PAGINATE
     ======================================================================== */
  function buildVisualSideBlocks(cv, photoDataUri, qrSvg, skillStyle, migratedSections, L) {
    const blocks = [];
    const personal = cv.personal || {};

    const photoHtml = renderSidebarPhotoHtml(cv.photo, photoDataUri);
    if (photoHtml) blocks.push({ id: "side-photo", html: photoHtml, pinnedPage1: true });

    const contactHtml = renderSidebarContactHtml(personal, L);
    if (contactHtml) blocks.push({ id: "side-contact", html: contactHtml, pinnedPage1: true });

    const visSkills = (cv.skills || []).filter((s) => s.enabled !== false && s.showInVisual !== false);
    const techSkills = visSkills.filter((s) => s.group === "technical");
    const softSkills = visSkills.filter((s) => s.group !== "technical");

    if (techSkills.length) {
      blocks.push({
        id: "side-tech",
        html: `<div class="cv-side-block"><h3 class="cv-side-title">${esc(L.techSkills)}</h3>${renderSkillListHtml(techSkills, skillStyle, { darkBg: true })}</div>`,
      });
    }
    if (softSkills.length) {
      blocks.push({
        id: "side-soft",
        html: `<div class="cv-side-block"><h3 class="cv-side-title">${esc(L.softAndLang)}</h3>${renderSkillListHtml(softSkills, skillStyle, { darkBg: true })}</div>`,
      });
    }

    for (const sec of migratedSections || []) {
      const itemsHtml = (sec.items || []).map((it) => renderVisualItemHtml(sec.type, it, true)).join("");
      blocks.push({
        id: `side-sec-${sec.id}`,
        html: `<div class="cv-side-block"><h3 class="cv-side-title">${esc(sec.title)}</h3>${itemsHtml}</div>`,
      });
    }

    const qrHtml = renderSidebarQrHtml(cv.qr, qrSvg);
    if (qrHtml) blocks.push({ id: "side-qr", html: qrHtml, isQr: true });

    return blocks;
  }

  function buildMainUnits(cv, mainSections, extraSkillSection, eduCols, L, opts) {
    const { includeSummary = true, timelineRail = false } = opts || {};
    // Returns list of section chunks: { secId, headerHtml, units: [ { html, isGrid } ], isEduGrid, railClass }
    const chunks = [];
    const personal = cv.personal || {};

    if (includeSummary && personal.summary && personal.summary.trim()) {
      chunks.push({
        secId: "summary",
        headerHtml: renderSectionHeaderHtml(L.profile),
        units: [{ html: `<p class="cv-summary-text">${esc(personal.summary)}</p>` }],
      });
    }

    for (const sec of mainSections) {
      const isEdu = sec.type === "education" || sec.type === "certifications";
      const useRail = timelineRail && (sec.type === "experience" || sec.type === "projects" || sec.type === "achievements");
      const cols = isEdu ? resolveEduCols(sec.items.length, eduCols, "main") : 1;
      if (isEdu && cols === 2) {
        // Pair items into rows of 2 so pagination stays row-atomic
        const rows = [];
        for (let i = 0; i < sec.items.length; i += 2) {
          const pair = sec.items.slice(i, i + 2);
          rows.push({
            html: `<div class="cv-edu-grid" style="margin-bottom:${i + 2 < sec.items.length ? "7px" : "0"}">${pair
              .map((it) => renderVisualItemHtml(sec.type, it, false))
              .join("")}</div>`,
          });
        }
        chunks.push({
          secId: sec.id,
          headerHtml: renderSectionHeaderHtml(sec.title),
          units: rows,
          railClass: "",
        });
      } else {
        chunks.push({
          secId: sec.id,
          headerHtml: renderSectionHeaderHtml(sec.title),
          units: sec.items.map((it) => ({
            html: renderVisualItemHtml(sec.type, it, false),
          })),
          railClass: useRail ? "cv-timeline-rail" : "",
        });
      }
    }

    if (extraSkillSection) {
      chunks.push(extraSkillSection);
    }

    return chunks;
  }

  function buildSkillChunkForMain(skills, skillStyle, L, opts) {
    if (!skills.length) return null;
    const html = renderSkillListHtml(skills, skillStyle, { darkBg: false });
    const title = (opts && opts.compactTitle)
      ? (L.techSkills === "Technical Skills" ? "Skills & Competencies" : "Competencias y Habilidades")
      : `${L.techSkills} & ${L.softAndLang}`;
    return {
      secId: "skills-main",
      headerHtml: renderSectionHeaderHtml(title),
      units: [{ html }],
    };
  }

  function paginateMainChunks(measureFn, chunks, firstPageAvailH, nextPageAvailH, secGap, itemGap) {
    const pages = []; // each page: array of { secId, headerHtml, unitHtmls: [] }
    let currPage = [];
    let usedH = 0;
    let availH = firstPageAvailH;

    function startNewPage() {
      pages.push(currPage);
      currPage = [];
      usedH = 0;
      availH = nextPageAvailH;
    }

    for (const ch of chunks) {
      if (!ch.units.length) continue;
      const hdrH = measureFn(ch.headerHtml);

      for (let uIdx = 0; uIdx < ch.units.length; uIdx++) {
        const unit = ch.units[uIdx];
        const uH = measureFn(unit.html);

        const existingSec = currPage.find((s) => s.secId === ch.secId);
        const needsHeader = !existingSec;
        const secSpacing = currPage.length > 0 && needsHeader ? secGap : 0;
        const itemSpacing = existingSec ? itemGap : 0;
        const neededH = secSpacing + (needsHeader ? hdrH : 0) + itemSpacing + uH;

        if (usedH + neededH <= availH || (currPage.length === 0 && uIdx === 0)) {
          if (needsHeader) {
            currPage.push({ secId: ch.secId, headerHtml: ch.headerHtml, unitHtmls: [unit.html], railClass: ch.railClass || "" });
          } else {
            existingSec.unitHtmls.push(unit.html);
          }
          usedH += neededH;
        } else {
          startNewPage();
          // On fresh page, always include section header + current unit
          currPage.push({ secId: ch.secId, headerHtml: ch.headerHtml, unitHtmls: [unit.html], railClass: ch.railClass || "" });
          usedH += hdrH + uH;
        }
      }
    }

    if (currPage.length) pages.push(currPage);
    return { pages, lastPageUsedH: usedH, firstPageUsedH: pages.length === 1 ? usedH : firstPageAvailH };
  }

  function paginateSidebarBlocks(measureFn, blocks, firstPageAvailH, nextPageAvailH, blockGap) {
    const pages = [[]];
    let pIdx = 0;
    let usedH = 0;
    let availH = firstPageAvailH;

    for (const blk of blocks) {
      const h = measureFn(blk.html);
      const spacing = pages[pIdx].length > 0 ? blockGap : 0;
      if (usedH + spacing + h <= availH || pages[pIdx].length === 0) {
        pages[pIdx].push(blk);
        usedH += spacing + h;
      } else {
        pages.push([blk]);
        pIdx += 1;
        usedH = h;
        availH = nextPageAvailH;
      }
    }
    return { pages, firstPageUsedH: pages.length === 1 ? usedH : firstPageAvailH };
  }

  function evaluateSidebarAttempt(cv, photoDataUri, qrSvg, opts) {
    const { paperSize, palette, density, skillStyle, eduCols, migratedSectionIds, migrateSkillsToMain, L } = opts;
    const fontFamily = safeFont((cv.layout || {}).fontFamily);
    const templateId = safeTemplate((cv.layout || {}).template);
    const mh = createMeasureHost(paperSize, palette, density, fontFamily, templateId, null, (cv.layout || {}).fontScale, (cv.layout || {}).sideMargin);
    try {
      const dims = mh.dims;
      const sidePadX = density === "comfortable" ? 44 : density === "compact" ? 36 : 40;
      const sidePadY = density === "comfortable" ? 52 : density === "compact" ? 34 : 48;
      const sideInnerW = 268 - 3 - sidePadX;
      const sideAvailH = dims.h - sidePadY - 12;

      const mainPadX = density === "comfortable" ? 58 : density === "compact" ? 46 : 54;
      const mainPadY = density === "comfortable" ? 56 : density === "compact" ? 38 : 50;
      const mainInnerW = dims.w - 268 - mainPadX;
      const mainTotalAvailH = dims.h - mainPadY - 12;

      const migSet = new Set(migratedSectionIds || []);
      const allSections = cv.sections || [];
      const migratedSecs = allSections.filter((s) => migSet.has(s.id) || s.zoneAffinity === "sidebar");
      const mainSecs = allSections.filter((s) => !migSet.has(s.id) && s.zoneAffinity !== "sidebar");

      const visSkills = (cv.skills || []).filter((s) => s.enabled !== false && s.showInVisual !== false);
      const sideSkills = migrateSkillsToMain ? [] : visSkills;
      const mainSkillChunk = migrateSkillsToMain ? buildSkillChunkForMain(visSkills, skillStyle, L) : null;

      // Temporarily pass skills subset for sidebar
      const cvForSide = Object.assign({}, cv, { skills: sideSkills });
      const sideBlocks = buildVisualSideBlocks(cvForSide, photoDataUri, qrSvg, skillStyle, migratedSecs, L);

      const blockGap = density === "compact" ? 9 : 13;
      const sideRes = paginateSidebarBlocks(
        (html) => mh.measureHtml(html, sideInnerW, ""),
        sideBlocks,
        sideAvailH,
        dims.h - sidePadY - 46,
        blockGap
      );
      const sideTotalH = sideBlocks.reduce((acc, b, idx) => acc + mh.measureHtml(b.html, sideInnerW, "") + (idx ? blockGap : 0), 0);

      const headerHtml = renderMainHeaderHtml(cv.personal || {});
      const headerH = mh.measureHtml(headerHtml, mainInnerW, "") + (density === "compact" ? 9 : 12);
      const mainChunks = buildMainUnits(cv, mainSecs, mainSkillChunk, eduCols, L);
      const secGap = density === "comfortable" ? 15 : density === "compact" ? 9 : 12;
      const itemGap = density === "comfortable" ? 10 : density === "compact" ? 6 : 8;

      const mainRes = paginateMainChunks(
        (html) => mh.measureHtml(html, mainInnerW, ""),
        mainChunks,
        mainTotalAvailH - headerH,
        dims.h - 46 - 48, // p2 fullwidth or p2 sidebar body
        secGap,
        itemGap
      );

      // Compute single-page exact height check
      const mainSingleH =
        headerH +
        mainChunks.reduce((acc, ch, ci) => {
          const hH = mh.measureHtml(ch.headerHtml, mainInnerW, "");
          const uH = ch.units.reduce((ua, u, ui) => ua + mh.measureHtml(u.html, mainInnerW, "") + (ui ? itemGap : 0), 0);
          return acc + hH + uH + (ci ? secGap : 0);
        }, 0);

      const fitsOnePage = sideRes.pages.length === 1 && mainRes.pages.length === 1 && sideTotalH <= sideAvailH && mainSingleH <= mainTotalAvailH;

      return {
        geometry: "sidebar",
        density,
        skillStyle,
        eduCols,
        migratedSectionIds: Array.from(migSet),
        migrateSkillsToMain: !!migrateSkillsToMain,
        fitsOnePage,
        sidePages: sideRes.pages,
        mainPages: mainRes.pages,
        headerHtml,
        sidePct: Math.round((sideTotalH / sideAvailH) * 100),
        mainFirstPct: Math.round((mainSingleH / mainTotalAvailH) * 100),
        mainAvailFirst: mainTotalAvailH - headerH,
        mainSingleH: mainSingleH - headerH,
        totalPages: Math.max(sideRes.pages.length, mainRes.pages.length),
      };
    } finally {
      mh.destroy();
    }
  }

  function evaluateBannerAttempt(cv, photoDataUri, qrSvg, opts) {
    const { paperSize, palette, density, skillStyle, eduCols, L } = opts;
    const fontFamily = safeFont((cv.layout || {}).fontFamily);
    const templateInfo = templateDef((cv.layout || {}).template);
    const templateId = templateInfo.id;
    const isModular = templateId === "modular_cards";
    const timelineRail = templateId === "timeline_modern";
    const mh = createMeasureHost(paperSize, palette, density, fontFamily, templateId, null, (cv.layout || {}).fontScale, (cv.layout || {}).sideMargin);
    try {
      const dims = mh.dims;
      const bodyPadX = isModular ? 52 : density === "compact" ? 52 : 60;
      const cardPadX = isModular ? 26 : 0;
      const bodyInnerW = dims.w - bodyPadX - cardPadX;
      const headerHtml = renderBannerHeaderHtml(
        cv.personal || {},
        cv.photo,
        photoDataUri,
        cv.qr,
        qrSvg,
        templateInfo.header || "banner"
      );
      const headerH = mh.measureHtml(headerHtml, dims.w, "") + (isModular ? (density === "compact" ? 14 : 20) : 0);
      const bodyAvailFirst = dims.h - headerH - (isModular ? (density === "compact" ? 24 : 34) : density === "compact" ? 30 : 40) - 12;
      const bodyAvailNext = dims.h - 46 - 48 - 12;

      const allSections = cv.sections || [];
      const visSkills = (cv.skills || []).filter((s) => s.enabled !== false && s.showInVisual !== false);
      const skillChunk = buildSkillChunkForMain(visSkills, skillStyle, L, { compactTitle: true });

      // Build sections; if both skills and education exist and fit nicely in a 2-col footer grid, check single-page grid!
      const nonEduSecs = allSections.filter((s) => s.type !== "education" && s.type !== "certifications");
      const eduSecs = allSections.filter((s) => s.type === "education" || s.type === "certifications");

      const secGap = density === "compact" ? 9 : 12;
      const itemGap = density === "compact" ? 6 : 8;
      const cardExtraH = isModular ? (density === "compact" ? 15 : 22) : 0;

      const linearSections = allSections;
      const chunks = buildMainUnits(cv, linearSections, skillChunk, eduCols === "auto" ? 2 : eduCols, L, { timelineRail });

      // Also test if bottom 2-col grid (Skills left + Education right) saves even more vertical space for 1 page!
      let bottomGridHtml = "";
      if (skillChunk && eduSecs.length) {
        const leftSkillHtml = `<div class="cv-vis-section">${skillChunk.headerHtml}${skillChunk.units.map((u) => u.html).join("")}</div>`;
        const rightEduHtml = eduSecs
          .map(
            (s) =>
              `<div class="cv-vis-section">${renderSectionHeaderHtml(s.title)}<div class="cv-edu-list">${s.items
                .map((it) => renderVisualItemHtml(s.type, it, false))
                .join("")}</div></div>`
          )
          .join("");
        bottomGridHtml = `<div class="cv-banner-bottom-grid"><div>${leftSkillHtml}</div><div>${rightEduHtml}</div></div>`;
      }

      const chunksWithGrid = bottomGridHtml
        ? buildMainUnits(cv, nonEduSecs, null, 2, L, { timelineRail }).concat([
            { secId: "banner-bottom-grid", headerHtml: "", units: [{ html: bottomGridHtml }], railClass: "" },
          ])
        : chunks;

      const gridTotalH = chunksWithGrid.reduce((acc, ch, ci) => {
        const isGrid = ch.secId === "banner-bottom-grid";
        const wMeasure = isGrid ? dims.w - bodyPadX : bodyInnerW;
        const hH = ch.headerHtml ? mh.measureHtml(ch.headerHtml, wMeasure, "") + cardExtraH : 0;
        const uH = ch.units.reduce((ua, u, ui) => ua + mh.measureHtml(u.html, wMeasure, "") + (ui ? itemGap : 0), 0);
        return acc + hH + uH + (ci ? secGap : 0);
      }, 0);

      if (gridTotalH <= bodyAvailFirst) {
        return {
          geometry: "banner",
          density,
          skillStyle,
          eduCols: 2,
          fitsOnePage: true,
          headerHtml,
          mainPages: [
            chunksWithGrid.map((ch) => ({
              secId: ch.secId,
              headerHtml: ch.headerHtml,
              unitHtmls: ch.units.map((u) => u.html),
              railClass: ch.railClass || "",
            })),
          ],
          firstPct: Math.round((gridTotalH / bodyAvailFirst) * 100),
          totalPages: 1,
        };
      }

      // Otherwise linear multi-page pagination
      const linearRes = paginateMainChunks(
        (html) => mh.measureHtml(html, bodyInnerW, "") + (cardExtraH ? cardExtraH * 0.45 : 0),
        chunks,
        bodyAvailFirst,
        bodyAvailNext,
        secGap,
        itemGap
      );
      return {
        geometry: "banner",
        density,
        skillStyle,
        eduCols: eduCols === "auto" ? 2 : eduCols,
        fitsOnePage: linearRes.pages.length === 1,
        headerHtml,
        mainPages: linearRes.pages,
        firstPct: Math.round((linearRes.firstPageUsedH / bodyAvailFirst) * 100),
        totalPages: linearRes.pages.length,
      };
    } finally {
      mh.destroy();
    }
  }

  function evaluateTopSplitAttempt(cv, photoDataUri, qrSvg, opts) {
    const { paperSize, palette, density, skillStyle, L } = opts;
    const fontFamily = safeFont((cv.layout || {}).fontFamily);
    const templateInfo = templateDef((cv.layout || {}).template);
    const templateId = templateInfo.id;
    const isCompactSplit = templateInfo.splitVariant === "compact_two_col";
    const isSwiss = templateInfo.splitVariant === "swiss_minimal";
    const mh = createMeasureHost(paperSize, palette, density, fontFamily, templateId, null, (cv.layout || {}).fontScale, (cv.layout || {}).sideMargin);
    try {
      const dims = mh.dims;
      const headerHtml = renderBannerHeaderHtml(
        cv.personal || {},
        cv.photo,
        photoDataUri,
        cv.qr,
        qrSvg,
        templateInfo.header || "banner"
      );
      const headerH = mh.measureHtml(headerHtml, dims.w, "");
      const bodyPadY = isCompactSplit ? 34 : isSwiss ? (density === "compact" ? 28 : 38) : density === "compact" ? 30 : 42;
      const bodyAvailFirst = dims.h - headerH - bodyPadY - 12;
      const bodyAvailNext = dims.h - 46 - 48 - 12;

      const leftRatio = isCompactSplit ? 0.57 : isSwiss ? 0.66 : 0.64;
      const leftOuterW = Math.round(dims.w * leftRatio);
      const rightOuterW = dims.w - leftOuterW;
      const leftPadX = isCompactSplit ? 44 : isSwiss ? (density === "compact" ? 42 : 50) : density === "compact" ? 42 : 50;
      const rightPadX = isCompactSplit ? 44 : isSwiss ? (density === "compact" ? 39 : 46) : density === "compact" ? 36 : 44;
      const leftInnerW = leftOuterW - leftPadX;
      const rightInnerW = rightOuterW - rightPadX;

      const allSections = cv.sections || [];
      const visSkills = (cv.skills || []).filter((s) => s.enabled !== false && s.showInVisual !== false);
      const skillChunk = buildSkillChunkForMain(visSkills, skillStyle, L, { compactTitle: true });

      let leftSecs = [];
      let rightMainSecs = [];
      if (isCompactSplit) {
        const expSecs = allSections.filter((s) => s.type === "experience" && s.zoneAffinity !== "sidebar");
        const eduLeftSecs = allSections.filter((s) => s.type === "education" && s.zoneAffinity !== "sidebar");
        const extraLeftSecs = allSections.filter(
          (s) => s.zoneAffinity !== "sidebar" && (s.type === "achievements" || s.type === "custom")
        );
        leftSecs = expSecs.concat(eduLeftSecs, extraLeftSecs);
        const leftSet = new Set(leftSecs);
        rightMainSecs = allSections.filter((s) => !leftSet.has(s));
      } else {
        rightMainSecs = allSections.filter(
          (s) => s.type === "education" || s.type === "certifications" || s.zoneAffinity === "sidebar"
        );
        leftSecs = allSections.filter((s) => !rightMainSecs.includes(s));
      }

      const leftChunks = buildMainUnits(cv, leftSecs, null, 1, L, { includeSummary: true });

      let rightChunks = [];
      if (isCompactSplit) {
        const rightProjects = rightMainSecs.filter((s) => s.type === "projects");
        const rightRest = rightMainSecs.filter((s) => s.type !== "projects");
        rightChunks = buildMainUnits(cv, rightProjects, skillChunk, 1, L, { includeSummary: false }).concat(
          buildMainUnits(cv, rightRest, null, 1, L, { includeSummary: false })
        );
      } else {
        rightChunks = buildMainUnits(cv, rightMainSecs, null, 1, L, { includeSummary: false });
        if (skillChunk) rightChunks = [skillChunk].concat(rightChunks);
      }

      const secGap = density === "compact" ? 9 : 12;
      const itemGap = density === "compact" ? 6 : 8;

      const leftRes = paginateMainChunks(
        (html) => mh.measureHtml(html, leftInnerW, ""),
        leftChunks,
        bodyAvailFirst,
        bodyAvailNext,
        secGap,
        itemGap
      );
      const rightRes = paginateMainChunks(
        (html) => mh.measureHtml(html, rightInnerW, ""),
        rightChunks,
        bodyAvailFirst,
        bodyAvailNext,
        secGap,
        itemGap
      );

      const totalPages = Math.max(leftRes.pages.length, rightRes.pages.length, 1);
      return {
        geometry: "top_split",
        density,
        skillStyle,
        eduCols: 1,
        fitsOnePage: totalPages === 1,
        headerHtml,
        leftPages: leftRes.pages,
        rightPages: rightRes.pages,
        firstPct: Math.max(
          Math.round((leftRes.firstPageUsedH / bodyAvailFirst) * 100),
          Math.round((rightRes.firstPageUsedH / bodyAvailFirst) * 100)
        ),
        totalPages,
      };
    } finally {
      mh.destroy();
    }
  }

  /* ========================================================================
     PLANTILLAS DE DISEÑO FORZADAS (layout con foto, sin auto-cascada)
     ======================================================================== */
  function computeTemplatePlan(cv, photoDataUri, qrSvg, opts) {
    const {
      templateInfo,
      paperSize,
      palette,
      baseDensity,
      baseSkillStyle,
      reqSkillStyle,
      reqEduCols,
      reqDensity,
      pageTarget,
      visSkills,
      L,
      decisions,
    } = opts;

    const templateLabel = templateInfo.name;
    const isSidebar = templateInfo.kind === "sidebar";
    const isTopSplit = templateInfo.kind === "top_split";

    let skillStyle = baseSkillStyle;
    if (reqSkillStyle === "auto") {
      if (templateInfo.defaultSkillStyle) {
        skillStyle = visSkills.length > 14 ? "chips" : templateInfo.defaultSkillStyle;
      } else if (isSidebar) {
        skillStyle = baseSkillStyle; // mantiene barras/segmentos equilibrados en la barra lateral
      } else if (isTopSplit) {
        skillStyle = visSkills.length <= 10 ? "bars" : visSkills.length <= 14 ? "segments" : "chips";
      } else if (visSkills.length > 8) {
        skillStyle = "chips";
      }
    }

    const evaluate = (density, style, eduColsOverride) => {
      const effectiveEduCols = eduColsOverride !== undefined ? eduColsOverride : reqEduCols;
      if (isSidebar) {
        return evaluateSidebarAttempt(cv, photoDataUri, qrSvg, {
          paperSize,
          palette,
          density,
          skillStyle: style,
          eduCols: effectiveEduCols,
          migratedSectionIds: [],
          migrateSkillsToMain: false,
          L,
        });
      }
      if (isTopSplit) {
        return evaluateTopSplitAttempt(cv, photoDataUri, qrSvg, {
          paperSize,
          palette,
          density,
          skillStyle: style,
          L,
        });
      }
      return evaluateBannerAttempt(cv, photoDataUri, qrSvg, {
        paperSize,
        palette,
        density,
        skillStyle: style,
        eduCols: effectiveEduCols,
        L,
      });
    };

    if (pageTarget !== "multipage") {
      const attempt = evaluate(baseDensity, skillStyle);
      if (attempt.fitsOnePage) {
        decisions.push(`Plantilla '${templateLabel}': 1 página con densidad ${baseDensity}.`);
        return { ...attempt, template: templateInfo.id, decisions, overflowWarning: null };
      }

      if (isSidebar && reqEduCols === "auto" && attempt.mainPages && attempt.mainPages.length > 1) {
        const twoColAttempt = evaluate(baseDensity, skillStyle, 2);
        if (twoColAttempt.fitsOnePage) {
          decisions.push(`Plantilla '${templateLabel}': formación en 2 columnas a la derecha para mantener 1 página.`);
          return { ...twoColAttempt, template: templateInfo.id, decisions, overflowWarning: null };
        }
      }

      if (isSidebar && reqSkillStyle === "auto" && attempt.sidePages && attempt.sidePages.length > 1) {
        for (const fallbackSt of ["segments", "chips"]) {
          const skAttempt = evaluate(baseDensity, fallbackSt);
          if (skAttempt.fitsOnePage) {
            decisions.push(`Plantilla '${templateLabel}': barra lateral ajustada con estilo '${fallbackSt}'.`);
            return { ...skAttempt, template: templateInfo.id, decisions, overflowWarning: null };
          }
        }
      }

      if (reqDensity === "auto") {
        const compactSkill = (isSidebar || isTopSplit) && reqSkillStyle === "auto" && !attempt.fitsOnePage && visSkills.length > 10
          ? "chips"
          : skillStyle;
        const compact = evaluate("compact", compactSkill, reqEduCols === "auto" && !isTopSplit ? 2 : reqEduCols);
        if (compact.fitsOnePage) {
          decisions.push(`Plantilla '${templateLabel}': densidad compacta para mantener 1 página.`);
          return { ...compact, template: templateInfo.id, decisions, overflowWarning: null };
        }
      }
    }

    const multiDensity = pageTarget === "1page" ? "compact" : baseDensity;
    const multi = evaluate(multiDensity, skillStyle);
    const warn =
      pageTarget === "1page" && multi.totalPages > 1
        ? `El contenido excede 1 página (${multi.totalPages} págs. generadas para evitar recortes).`
        : null;
    decisions.push(
      `Plantilla '${templateLabel}': paginación multipágina limpia (${multi.totalPages} páginas).`
    );
    return { ...multi, template: templateInfo.id, decisions, overflowWarning: warn };
  }

  /* ========================================================================
     CASCADA AUTO-LAYOUT (4 niveles) Y PLANTILLAS FORZADAS
     ======================================================================== */
  function computeVisualPlan(cv, photoDataUri, qrSvg) {
    const layout = cv.layout || {};
    const lang = cv.lang || "es";
    const L = getLabels(lang);
    const paperSize = layout.paperSize || "letter";
    const palette = safePalette(layout.palette || DEFAULT_PALETTE);
    const mode = layout.mode || "auto"; // auto | sidebar | banner
    const pageTarget = layout.pageTarget || "auto"; // auto | 1page | multipage
    const reqDensity = layout.density || "auto"; // auto | comfortable | balanced | compact
    const reqSkillStyle = layout.skillStyle || "auto";
    const reqEduCols = layout.educationColumns || "auto";
    const allowMigration = layout.allowZoneMigration !== false;

    const visSkills = (cv.skills || []).filter((s) => s.enabled !== false && s.showInVisual !== false);
    const baseSkillStyle = resolveSkillStyle(visSkills, reqSkillStyle);
    const baseDensity = reqDensity === "auto" ? "balanced" : reqDensity;
    const template = safeTemplate(layout.template);
    const templateInfo = templateDef(template);
    const decisions = [];

    if (reqSkillStyle === "auto" && baseSkillStyle !== "bars") {
      decisions.push(`Nivel 1: ${visSkills.length} habilidades → estilo automático '${baseSkillStyle}'.`);
    }

    if (templateInfo.kind === "sidebar" || templateInfo.kind === "banner" || templateInfo.kind === "top_split") {
      return computeTemplatePlan(cv, photoDataUri, qrSvg, {
        templateInfo,
        paperSize,
        palette,
        baseDensity,
        baseSkillStyle,
        reqSkillStyle,
        reqEduCols,
        reqDensity,
        pageTarget,
        visSkills,
        L,
        decisions,
      });
    }

    // Try Level 1..3 1-page fits (unless user asked explicitly for multipage)
    if (pageTarget !== "multipage") {
      if (mode !== "banner") {
        // Attempt 1: Standard Sidebar (Estudios siempre permanece en el área blanca derecha)
        let attempt = evaluateSidebarAttempt(cv, photoDataUri, qrSvg, {
          paperSize,
          palette,
          density: baseDensity,
          skillStyle: baseSkillStyle,
          eduCols: reqEduCols,
          migratedSectionIds: [],
          migrateSkillsToMain: false,
          L,
        });

        if (attempt.fitsOnePage) {
          if (reqDensity === "auto" && attempt.mainFirstPct < 72 && attempt.sidePct < 75) {
            const comfy = evaluateSidebarAttempt(cv, photoDataUri, qrSvg, {
              paperSize,
              palette,
              density: "comfortable",
              skillStyle: baseSkillStyle,
              eduCols: reqEduCols,
              migratedSectionIds: [],
              migrateSkillsToMain: false,
              L,
            });
            if (comfy.fitsOnePage) {
              decisions.push("Nivel 1: Espacio amplio detectado → densidad 'Cómoda' en 1 página.");
              return { ...comfy, decisions, overflowWarning: null };
            }
          }
          decisions.push("Sidebar Acero & Corte Láser en 1 página con densidad equilibrada.");
          return { ...attempt, decisions, overflowWarning: null };
        }

        // Attempt 1b: Mantener Estudios a la derecha en 2 columnas antes de compactar o migrar
        if (attempt.mainPages.length > 1 && reqEduCols === "auto") {
          const eduTwoCol = evaluateSidebarAttempt(cv, photoDataUri, qrSvg, {
            paperSize,
            palette,
            density: baseDensity,
            skillStyle: baseSkillStyle,
            eduCols: 2,
            migratedSectionIds: [],
            migrateSkillsToMain: false,
            L,
          });
          if (eduTwoCol.fitsOnePage) {
            decisions.push("Nivel 1: Formación en 2 columnas dentro del área derecha para mantener 1 página.");
            return { ...eduTwoCol, decisions, overflowWarning: null };
          }
        }

        // Attempt 2: Compact Density in Sidebar (Estudios sigue a la derecha, floor 8.7pt)
        if (reqDensity !== "comfortable") {
          const compactStyle = reqSkillStyle === "auto" && attempt.sidePages.length > 1 ? "chips" : baseSkillStyle;
          for (const colsTry of reqEduCols === "auto" ? [1, 2] : [reqEduCols]) {
            const compactSide = evaluateSidebarAttempt(cv, photoDataUri, qrSvg, {
              paperSize,
              palette,
              density: "compact",
              skillStyle: compactStyle,
              eduCols: colsTry,
              migratedSectionIds: [],
              migrateSkillsToMain: false,
              L,
            });
            if (compactSide.fitsOnePage) {
              decisions.push("Nivel 1: Densidad optimizada a 'Compacta' en 1 página (Estudios a la derecha).");
              return { ...compactSide, decisions, overflowWarning: null };
            }
          }
        }

        // Attempt 3: Level 2 — Zone Migration (solo secciones flexibles que NO sean Educación)
        if (allowMigration) {
          if (attempt.mainPages.length > 1 && attempt.sidePct < 82) {
            const flexSecs = (cv.sections || []).filter(
              (s) => s.zoneAffinity === "flexible" && s.type !== "education"
            );
            if (flexSecs.length) {
              const migAttempt = evaluateSidebarAttempt(cv, photoDataUri, qrSvg, {
                paperSize,
                palette,
                density: baseDensity,
                skillStyle: baseSkillStyle,
                eduCols: reqEduCols,
                migratedSectionIds: [flexSecs[0].id],
                migrateSkillsToMain: false,
                L,
              });
              if (migAttempt.fitsOnePage) {
                decisions.push(`Nivel 2: Se migró '${flexSecs[0].title}' a la barra lateral para equilibrar en 1 página.`);
                return { ...migAttempt, decisions, overflowWarning: null };
              }
            }
          }

          if (attempt.sidePages.length > 1) {
            const fallbackStyles = reqSkillStyle === "auto" ? ["segments", "chips"] : [baseSkillStyle];
            for (const st of fallbackStyles) {
              const skAttempt = evaluateSidebarAttempt(cv, photoDataUri, qrSvg, {
                paperSize,
                palette,
                density: baseDensity,
                skillStyle: st,
                eduCols: reqEduCols,
                migratedSectionIds: [],
                migrateSkillsToMain: false,
                L,
              });
              if (skAttempt.fitsOnePage) {
                decisions.push(`Nivel 1: Barra lateral ajustada cambiando habilidades a '${st}'.`);
                return { ...skAttempt, decisions, overflowWarning: null };
              }
            }
            if (attempt.mainFirstPct < 75) {
              const migSk = evaluateSidebarAttempt(cv, photoDataUri, qrSvg, {
                paperSize,
                palette,
                density: baseDensity,
                skillStyle: reqSkillStyle === "auto" ? "chips" : baseSkillStyle,
                eduCols: reqEduCols,
                migratedSectionIds: [],
                migrateSkillsToMain: true,
                L,
              });
              if (migSk.fitsOnePage) {
                decisions.push("Nivel 2: Barra lateral saturada → competencias migradas a grilla en cuerpo principal.");
                return { ...migSk, decisions, overflowWarning: null };
              }
            }
          }
        }
      }

      // Attempt 4: Level 3 — Banner Industrial Superior (+35% ancho útil)
      if (mode === "auto" || mode === "banner") {
        const bannerBalanced = evaluateBannerAttempt(cv, photoDataUri, qrSvg, {
          paperSize,
          palette,
          density: baseDensity,
          skillStyle: reqSkillStyle === "auto" && visSkills.length > 8 ? "chips" : baseSkillStyle,
          eduCols: reqEduCols,
          L,
        });
        if (bannerBalanced.fitsOnePage) {
          if (mode === "auto") {
            decisions.push("Nivel 3: Reorganizado a Banner Industrial Superior (+35% ancho útil) para encajar en 1 página legible.");
          } else {
            decisions.push("Modo Banner Industrial Superior en 1 página.");
          }
          return { ...bannerBalanced, decisions, overflowWarning: null };
        }

        if (reqDensity !== "comfortable") {
          const bannerCompact = evaluateBannerAttempt(cv, photoDataUri, qrSvg, {
            paperSize,
            palette,
            density: "compact",
            skillStyle: reqSkillStyle === "auto" ? "chips" : baseSkillStyle,
            eduCols: 2,
            L,
          });
          if (bannerCompact.fitsOnePage) {
            decisions.push(
              mode === "auto"
                ? "Nivel 3 + Compacto: Reorganizado a Banner Industrial Superior (densidad compacta, 1 página)."
                : "Modo Banner Industrial Superior en densidad compacta (1 página)."
            );
            return { ...bannerCompact, decisions, overflowWarning: null };
          }
        }
      }
    }

    // Attempt 5: Level 4 — Explicit Multi-Page Pagination (comfortable/balanced readable typography)
    const multiDensity = pageTarget === "1page" ? "compact" : baseDensity;
    if (mode === "banner") {
      const banMulti = evaluateBannerAttempt(cv, photoDataUri, qrSvg, {
        paperSize,
        palette,
        density: multiDensity,
        skillStyle: reqSkillStyle === "auto" && visSkills.length > 10 ? "chips" : baseSkillStyle,
        eduCols: reqEduCols,
        L,
      });
      const warn = pageTarget === "1page" && banMulti.totalPages > 1
        ? `El contenido excede 1 página (${banMulti.totalPages} págs. generadas para evitar recortes).`
        : null;
      decisions.push(`Nivel 4: Paginación multipágina limpia en Banner (${banMulti.totalPages} páginas).`);
      return { ...banMulti, decisions, overflowWarning: warn };
    }

    const sideMulti = evaluateSidebarAttempt(cv, photoDataUri, qrSvg, {
      paperSize,
      palette,
      density: multiDensity,
      skillStyle: baseSkillStyle,
      eduCols: reqEduCols,
      migratedSectionIds: [],
      migrateSkillsToMain: false,
      L,
    });
    const warn = pageTarget === "1page" && sideMulti.totalPages > 1
      ? `El contenido excede 1 página (${sideMulti.totalPages} págs. generadas para evitar recortes).`
      : null;
    decisions.push(`Nivel 4: Paginación multipágina editorial (${sideMulti.totalPages} páginas, sin cortes ni encabezados huérfanos).`);
    return { ...sideMulti, decisions, overflowWarning: warn };
  }

  /* ========================================================================
     RENDER VISUAL PAGES TO DOM
     ======================================================================== */
  function renderVisual(container, payload) {
    const cv = payload.cv;
    const layout = cv.layout || {};
    const lang = cv.lang || "es";
    const L = getLabels(lang);
    const paperSize = layout.paperSize || "letter";
    const palette = safePalette(layout.palette || DEFAULT_PALETTE);
    const fontFamily = safeFont(layout.fontFamily || DEFAULT_FONT);
    const template = safeTemplate(layout.template);
    const fontScale = safeFontScale(layout.fontScale);
    const sideMargin = safeSideMargin(layout.sideMargin);
    const page2StylePref = layout.page2Style || "auto";

    const plan = computeVisualPlan(cv, payload.photoDataUri, payload.qrSvg);
    const root = document.createElement("div");
    root.className = `cv-sheet-root palette-${palette} font-${fontFamily} template-${template} fontscale-${fontScale} margin-${sideMargin}`;

    const totalPages = plan.totalPages;
    const personal = cv.personal || {};
    const occupancyByPage = [];

    for (let p = 0; p < totalPages; p++) {
      const pageEl = document.createElement("div");
      pageEl.className = `cv-page ${paperSize === "a4" ? "paper-a4" : ""} density-${plan.density}`;

      if (plan.geometry === "top_split") {
        const leftSecs = (plan.leftPages && plan.leftPages[p]) || [];
        const rightSecs = (plan.rightPages && plan.rightPages[p]) || [];
        const renderSec = (s) =>
          `<section class="cv-vis-section ${s.railClass || ""}">${s.headerHtml}${s.unitHtmls.join("")}</section>`;
        if (p === 0) {
          pageEl.innerHTML = `
            ${plan.headerHtml}
            <div class="cv-top-split-body">
              <div class="cv-top-split-left">${leftSecs.map(renderSec).join("")}</div>
              <div class="cv-top-split-right">${rightSecs.map(renderSec).join("")}</div>
            </div>`;
        } else if (leftSecs.length && rightSecs.length) {
          pageEl.innerHTML = `
            <header class="cv-p2-header">
              <span class="cv-p2-name">${esc(personal.fullName)}</span>
              <span class="cv-p2-meta">${esc(L.pageWord)} ${p + 1} ${esc(L.ofWord)} ${totalPages}</span>
            </header>
            <div class="cv-top-split-body">
              <div class="cv-top-split-left">${leftSecs.map(renderSec).join("")}</div>
              <div class="cv-top-split-right">${rightSecs.map(renderSec).join("")}</div>
            </div>`;
        } else {
          const allOverflow = leftSecs.concat(rightSecs);
          pageEl.innerHTML = `
            <header class="cv-p2-header">
              <span class="cv-p2-name">${esc(personal.fullName)}</span>
              <span class="cv-p2-meta">${esc(L.pageWord)} ${p + 1} ${esc(L.ofWord)} ${totalPages}</span>
            </header>
            <div class="cv-p2-body">${allOverflow.map(renderSec).join("")}</div>`;
        }
      } else if (plan.geometry === "banner") {
        const mainSecs = plan.mainPages[p] || [];
        if (p === 0) {
          pageEl.innerHTML = `
            ${plan.headerHtml}
            <div class="cv-banner-body">
              ${mainSecs
                .map((s) =>
                  s.secId === "banner-bottom-grid"
                    ? s.unitHtmls.join("")
                    : `<section class="cv-vis-section ${s.railClass || ""}">${s.headerHtml}${s.unitHtmls.join("")}</section>`
                )
                .join("")}
            </div>`;
        } else {
          pageEl.innerHTML = `
            <header class="cv-p2-header">
              <span class="cv-p2-name">${esc(personal.fullName)}</span>
              <span class="cv-p2-meta">${esc(L.pageWord)} ${p + 1} ${esc(L.ofWord)} ${totalPages}</span>
            </header>
            <div class="cv-p2-body">
              ${mainSecs.map((s) => `<section class="cv-vis-section ${s.railClass || ""}">${s.headerHtml}${s.unitHtmls.join("")}</section>`).join("")}
            </div>`;
        }
      } else {
        // Sidebar geometry
        const sideBlocks = (plan.sidePages && plan.sidePages[p]) || [];
        const mainSecs = (plan.mainPages && plan.mainPages[p]) || [];
        const useSidebarOnPage = p === 0 || sideBlocks.length > 0 || page2StylePref === "sidebar";

        if (useSidebarOnPage) {
          const sideTopBrand =
            p > 0
              ? `<div class="cv-side-continuation-brand"><div class="name">${esc(personal.fullName)}</div><div class="page-tag">${esc(L.pageWord)} ${p + 1} ${esc(L.ofWord)} ${totalPages}</div></div>`
              : "";
          const sideHtml = `<aside class="cv-sidebar">${sideTopBrand}${sideBlocks.map((b) => b.html).join("")}</aside>`;
          const mainHeader = p === 0 ? plan.headerHtml : "";
          const mainHtml = `
            <main class="cv-main">
              ${mainHeader}
              ${mainSecs.map((s) => `<section class="cv-vis-section ${s.railClass || ""}">${s.headerHtml}${s.unitHtmls.join("")}</section>`).join("")}
            </main>`;
          pageEl.innerHTML = `<div class="cv-visual-split">${sideHtml}${mainHtml}</div>`;
        } else {
          pageEl.innerHTML = `
            <header class="cv-p2-header">
              <span class="cv-p2-name">${esc(personal.fullName)}</span>
              <span class="cv-p2-meta">${esc(L.pageWord)} ${p + 1} ${esc(L.ofWord)} ${totalPages}</span>
            </header>
            <div class="cv-p2-body">
              ${mainSecs.map((s) => `<section class="cv-vis-section ${s.railClass || ""}">${s.headerHtml}${s.unitHtmls.join("")}</section>`).join("")}
            </div>`;
        }
      }

      root.appendChild(pageEl);
    }

    container.innerHTML = "";
    container.appendChild(root);

    // Ritmo vertical elástico seguro en 1 página (sin desbordar)
    const pageEls = root.querySelectorAll(".cv-page");
    if (totalPages === 1 && !plan.overflowWarning && pageEls.length === 1) {
      const pEl = pageEls[0];
      const maxColBottom = (col) => {
        if (!col) return 0;
        return Array.from(col.children).reduce((m, c) => Math.max(m, c.offsetTop + c.offsetHeight), 0);
      };
      const targetMainCol = pEl.querySelector(".cv-main, .cv-banner-body, .cv-top-split-left");
      const rightSplitCol = pEl.querySelector(".cv-top-split-right");
      if (targetMainCol) {
        const secCount = targetMainCol.querySelectorAll(":scope > .cv-vis-section").length;
        const spare = pEl.clientHeight - 24 - maxColBottom(targetMainCol);
        if (spare > 20 && secCount >= 2) {
          const boost = Math.min(9, Math.floor(spare / secCount));
          pEl.style.setProperty("--cv-elastic-gap", `${boost}px`);
          const overMain = maxColBottom(targetMainCol) > pEl.clientHeight - 16;
          const overRight = rightSplitCol && maxColBottom(rightSplitCol) > pEl.clientHeight - 16;
          if (overMain || overRight) {
            pEl.style.setProperty("--cv-elastic-gap", "0px");
          }
        }
      }
      const sideCol = pEl.querySelector(".cv-sidebar");
      if (sideCol) {
        const blkCount = sideCol.children.length;
        const spareSide = pEl.clientHeight - 22 - maxColBottom(sideCol);
        if (spareSide > 20 && blkCount >= 3) {
          const sBoost = Math.min(5, Math.floor(spareSide / blkCount));
          pEl.style.setProperty("--cv-side-elastic-gap", `${sBoost}px`);
          if (maxColBottom(sideCol) > pEl.clientHeight - 16) {
            pEl.style.setProperty("--cv-side-elastic-gap", "0px");
          }
        }
      }
    }

    // Measure actual page fill %
    pageEls.forEach((el, idx) => {
      let fillPct = 0;
      if (plan.geometry === "sidebar" && idx === 0) {
        fillPct = Math.max(plan.mainFirstPct || 0, plan.sidePct || 0);
      } else if ((plan.geometry === "banner" || plan.geometry === "top_split") && idx === 0) {
        fillPct = plan.firstPct || 0;
      } else {
        const inner = el.querySelector(".cv-p2-body, .cv-main, .cv-banner-body, .cv-top-split-left");
        if (inner) {
          const children = Array.from(inner.children);
          const contentBottom = children.reduce((m, c) => Math.max(m, c.offsetTop + c.offsetHeight), 0);
          fillPct = Math.min(100, Math.round((contentBottom / el.clientHeight) * 100));
        }
      }
      occupancyByPage.push(fillPct);
    });

    return {
      variant: "visual",
      pages: totalPages,
      template,
      templateName: templateDef(template).name,
      geometry: plan.geometry,
      density: plan.density,
      skillStyle: plan.skillStyle,
      sidebarOccupancyPct: plan.sidePct || null,
      occupancyByPage,
      overflowWarning: plan.overflowWarning,
      decisions: plan.decisions,
    };
  }

  /* ========================================================================
     RENDER ATS PAGES TO DOM (10 TEMPLATES: LINEAR & 2-COLUMN MONOCHROME)
     ======================================================================== */
  function toDisplayTitleName(raw) {
    const str = String(raw || "").trim();
    if (!str) return "";
    if (str !== str.toUpperCase()) return str;
    const minor = new Set(["de", "del", "la", "las", "los", "y", "e"]);
    return str
      .split(/\s+/)
      .map((w, idx) => {
        const low = w.toLocaleLowerCase("es-CL");
        if (idx > 0 && minor.has(low)) return low;
        return low.charAt(0).toLocaleUpperCase("es-CL") + low.slice(1);
      })
      .join(" ");
  }

  function atsContactIcon(kind) {
    switch (kind) {
      case "loc":
        return '<svg class="cv-ats-ico" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 1a4.5 4.5 0 0 0-4.5 4.5C3.5 8.8 8 14.5 8 14.5s4.5-5.7 4.5-9A4.5 4.5 0 0 0 8 1zm0 6.2a1.7 1.7 0 1 1 0-3.4 1.7 1.7 0 0 1 0 3.4z"/></svg>';
      case "mail":
        return '<svg class="cv-ats-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><rect x="1.5" y="3" width="13" height="10" rx="1.2"/><path d="M2 4l6 4.5L14 4"/></svg>';
      case "phone":
        return '<svg class="cv-ats-ico" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M3.6 1.5h2.2l1 3-1.4 1.1a9.5 9.5 0 0 0 4.9 4.9L11.4 9l3 1v2.2a1.5 1.5 0 0 1-1.6 1.5A11.3 11.3 0 0 1 2.1 3.1 1.5 1.5 0 0 1 3.6 1.5z"/></svg>';
      case "in":
        return '<span style="display:inline-flex;align-items:center;justify-content:center;width:10px;height:10px;border-radius:1.5px;background:#0F172A;color:#FFFFFF;font-size:6.5pt;font-weight:800;line-height:1;">in</span>';
      default:
        return '<svg class="cv-ats-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true"><circle cx="8" cy="8" r="6"/><path d="M2 8h12M8 2a8 8 0 0 1 0 12M8 2a8 8 0 0 0 0 12"/></svg>';
    }
  }

  function renderAts(container, payload) {
    const cv = payload.cv;
    const layout = cv.layout || {};
    const lang = cv.lang || "es";
    const L = getLabels(lang);
    const paperSize = layout.paperSize || "letter";
    const fontFamily = safeFont(layout.atsFontFamily || layout.fontFamily || DEFAULT_FONT);
    const atsTemplate = safeAtsTemplate(layout.atsTemplate);
    const atsInfo = atsTemplateDef(atsTemplate);
    const personal = cv.personal || {};

    const isCompactAts = atsTemplate === "ats_compact";
    const isExecAts = atsTemplate === "ats_executive";
    const isLatexAts = atsTemplate === "ats_latex_icons";
    const isSwissDatesAts = atsTemplate === "ats_swiss_dates";
    const isTechInlineAts = atsTemplate === "ats_tech_inline";
    const isTwoColSidebar = atsTemplate === "ats_two_col_sidebar";
    const isTwoColBalanced = atsTemplate === "ats_two_col_balanced";
    const isTwoColAts = isTwoColSidebar || isTwoColBalanced;
    const isTwoLineHeaderAts = atsTemplate === "ats_harvard" || atsTemplate === "ats_executive";

    const atsMetrics = isCompactAts
      ? { padX: 72, padY: 50, bottomPad: 24, secGap: 9, itemGap: 5 }
      : isExecAts
      ? { padX: 100, padY: 76, bottomPad: 36, secGap: 14, itemGap: 8 }
      : isTwoColAts
      ? { padX: 72, padY: 54, bottomPad: 26, secGap: 10, itemGap: 6 }
      : isLatexAts
      ? { padX: 88, padY: 60, bottomPad: 28, secGap: 10, itemGap: 5 }
      : isSwissDatesAts || isTechInlineAts
      ? { padX: 84, padY: 56, bottomPad: 26, secGap: 11, itemGap: 6 }
      : { padX: 92, padY: 72, bottomPad: 34, secGap: 13, itemGap: 7 };

    const mh = createMeasureHost(paperSize, "steel_cyan", "balanced", fontFamily, "auto", atsTemplate, layout.fontScale, layout.sideMargin);
    mh.box.classList.add("cv-ats-page");
    try {
      const dims = mh.dims;
      const cleanLinkedIn = (personal.linkedin || "").replace(/^https?:\/\/(www\.)?linkedin\.com\/in\//i, "").replace(/\/$/, "");

      const contactParts = isLatexAts
        ? [
            personal.location ? `<span class="cv-ats-ico-link">${atsContactIcon("loc")}<span>${esc(personal.location)}</span></span>` : "",
            personal.email ? `<a class="cv-ats-ico-link" href="mailto:${esc(personal.email.trim())}">${atsContactIcon("mail")}<span>${esc(personal.email)}</span></a>` : "",
            personal.phone ? `<a class="cv-ats-ico-link" href="${esc(telHref(personal.phone))}">${atsContactIcon("phone")}<span>${esc(personal.phone)}</span></a>` : "",
            personal.linkedin ? `<a class="cv-ats-ico-link" href="${esc(safeUrl(personal.linkedin))}">${atsContactIcon("in")}<span>${esc(cleanLinkedIn || personal.linkedin)}</span></a>` : "",
            personal.website ? `<a class="cv-ats-ico-link" href="${esc(safeUrl(personal.website))}">${atsContactIcon("web")}<span>${esc(personal.website)}</span></a>` : "",
          ].filter(Boolean)
        : [
            personal.location ? `<span>${esc(personal.location)}</span>` : "",
            personal.phone ? `<a href="${esc(telHref(personal.phone))}">${esc(personal.phone)}</a>` : "",
            personal.email ? `<a href="mailto:${esc(personal.email.trim())}">${esc(personal.email)}</a>` : "",
            personal.linkedin ? `<a href="${esc(safeUrl(personal.linkedin))}">LinkedIn: ${esc(personal.linkedin)}</a>` : "",
            personal.website ? `<a href="${esc(safeUrl(personal.website))}">${esc(personal.website)}</a>` : "",
          ].filter(Boolean);

      const displayName = isLatexAts ? toDisplayTitleName(personal.fullName) : personal.fullName;
      const contactSep = atsTemplate === "ats_harvard" ? "  ·  " : atsTemplate === "ats_modern" ? "  •  " : isLatexAts ? "" : "  |  ";
      const headerHtml = isTechInlineAts
        ? `
        <header class="cv-ats-header">
          <div class="cv-ats-tech-left">
            <h1 class="cv-ats-name">${esc(displayName)}</h1>
            ${personal.headline ? `<p class="cv-ats-headline">${esc(personal.headline)}</p>` : ""}
          </div>
          <div class="cv-ats-tech-right">${contactParts.join("")}</div>
        </header>`
        : `
        <header class="cv-ats-header">
          <h1 class="cv-ats-name">${esc(displayName)}</h1>
          ${personal.headline ? `<p class="cv-ats-headline">${esc(personal.headline)}</p>` : ""}
          <div class="cv-ats-contact">${contactParts.join(contactSep)}</div>
        </header>`;

      const bulMark = isExecAts ? "–" : isLatexAts ? "◦" : "•";
      const skillJoiner = isTechInlineAts ? " · " : ", ";

      const chunks = [];
      if (personal.summary && personal.summary.trim()) {
        chunks.push({
          secId: "ats-summary",
          zone: "main",
          headerHtml: `<h2 class="cv-ats-sec-title">${esc(L.profile)}</h2>`,
          units: [{ html: `<p class="cv-ats-summary">${esc(personal.summary)}</p>` }],
        });
      }

      const sections = cv.sections || [];
      const atsSkills = (cv.skills || []).filter((s) => s.enabled !== false && s.showInAts !== false);
      const skillGroups = groupSkillsByCategory(atsSkills);
      const skillChunk = skillGroups.length
        ? {
            secId: "ats-skills",
            zone: "side",
            headerHtml: `<h2 class="cv-ats-sec-title">${esc(L.atsSkillsTitle)}</h2>`,
            units: [
              {
                html: `<ul class="cv-ats-bullets">${skillGroups
                  .map(
                    (g) =>
                      `<li><span class="cv-ats-bul-mark">${bulMark}</span><strong>${esc(g.category)}:</strong> ${esc(
                        g.items.map((sk) => sk.atsName || sk.name).join(skillJoiner)
                      )}.</li>`
                  )
                  .join("")}</ul>`,
              },
            ],
          }
        : null;

      let skillsInserted = false;
      for (const sec of sections) {
        if (!isTwoColAts && (sec.type === "education" || sec.type === "certifications") && skillChunk && !skillsInserted) {
          chunks.push(skillChunk);
          skillsInserted = true;
        }
        const secTitle = sec.atsTitle || sec.title;
        const secHdrHtml = `<h2 class="cv-ats-sec-title">${esc(secTitle)}</h2>`;

        if (sec.type === "education" || sec.type === "certifications") {
          chunks.push({
            secId: `ats-${sec.id}`,
            zone: "side",
            headerHtml: secHdrHtml,
            units: (sec.items || []).map((it) => {
              const link = it.url ? ` (<a href="${esc(safeUrl(it.url))}">${esc(it.url)}</a>)` : "";
              if (isSwissDatesAts) {
                return {
                  html: `
                    <div class="cv-ats-swiss-row">
                      <div class="cv-ats-swiss-date">${esc(it.dates || "")}</div>
                      <div class="cv-ats-swiss-body"><strong>${esc(it.title)}</strong>${it.subtitle ? " — " + esc(it.subtitle) : ""}${link}</div>
                    </div>`,
                };
              }
              if (isLatexAts) {
                return {
                  html: `
                    <div class="cv-ats-edu-row">
                      <span><strong>${esc(it.title)}</strong>${it.subtitle ? ", " + esc(it.subtitle) : ""}${link}</span>
                      <span class="cv-ats-item-date">${esc(it.dates || "")}</span>
                    </div>`,
                };
              }
              return {
                html: `
                  <div class="cv-ats-edu-row">
                    <span>•  <strong>${esc(it.title)}</strong>${it.subtitle ? " — " + esc(it.subtitle) : ""}${link}</span>
                    <span class="cv-ats-item-date">${esc(it.dates || "")}</span>
                  </div>`,
              };
            }),
          });
        } else {
          const sep = sec.type === "projects" ? " | " : " — ";
          chunks.push({
            secId: `ats-${sec.id}`,
            zone: "main",
            headerHtml: secHdrHtml,
            units: (sec.items || []).map((it) => {
              const bulHtml =
                it.bullets && it.bullets.length
                  ? `<ul class="cv-ats-bullets">${it.bullets.map((b) => `<li><span class="cv-ats-bul-mark">${bulMark}</span>${esc(b)}</li>`).join("")}</ul>`
                  : "";
              const link = it.url ? ` — <a href="${esc(safeUrl(it.url))}">${esc(it.url)}</a>` : "";
              if (isSwissDatesAts) {
                return {
                  html: `
                    <div class="cv-ats-swiss-row">
                      <div class="cv-ats-swiss-date">${esc(it.dates || "")}</div>
                      <div class="cv-ats-swiss-body">
                        <div class="cv-ats-item-title"><strong>${esc(it.title)}</strong>${it.subtitle ? sep + esc(it.subtitle) : ""}${link}</div>
                        ${bulHtml}
                      </div>
                    </div>`,
                };
              }
              if (isTwoLineHeaderAts) {
                const subText = [it.subtitle, it.location].filter(Boolean).join(" · ");
                return {
                  html: `
                    <div class="cv-ats-item">
                      <div class="cv-ats-item-top">
                        <div class="cv-ats-item-title"><strong>${esc(it.title)}</strong>${!subText ? link : ""}</div>
                        ${it.dates ? `<div class="cv-ats-item-date">${esc(it.dates)}</div>` : ""}
                      </div>
                      ${subText || link ? `<div class="cv-ats-item-sub">${esc(subText)}${subText ? link : ""}</div>` : ""}
                      ${bulHtml}
                    </div>`,
                };
              }
              if (isLatexAts) {
                return {
                  html: `
                    <div class="cv-ats-item">
                      <div class="cv-ats-item-top">
                        <div class="cv-ats-item-title"><strong>${esc(it.title)}</strong>${it.subtitle ? ` – <span class="cv-ats-org-em">${esc(it.subtitle)}</span>` : ""}${link}</div>
                        ${it.dates ? `<div class="cv-ats-item-date">${esc(it.dates)}</div>` : ""}
                      </div>
                      ${bulHtml}
                    </div>`,
                };
              }
              return {
                html: `
                  <div class="cv-ats-item">
                    <div class="cv-ats-item-top">
                      <div class="cv-ats-item-title"><strong>${esc(it.title)}</strong>${it.subtitle ? sep + esc(it.subtitle) : ""}${link}</div>
                      ${it.dates ? `<div class="cv-ats-item-date">${esc(it.dates)}</div>` : ""}
                    </div>
                    ${bulHtml}
                  </div>`,
              };
            }),
          });
        }
      }
      if (!isTwoColAts && skillChunk && !skillsInserted) {
        chunks.push(skillChunk);
      }

      const mainChunks = isTwoColAts ? chunks.filter((c) => c.zone !== "side") : chunks;
      const sideChunks = isTwoColAts
        ? (skillChunk ? [skillChunk] : []).concat(chunks.filter((c) => c.zone === "side"))
        : [];

      const runAtsPass = (autofit) => {
        const m = autofit
          ? { padX: 76, padY: 50, bottomPad: 24, secGap: 9, itemGap: 5 }
          : atsMetrics;
        const innerW = dims.w - m.padX;
        const firstAvail = dims.h - m.padY - 2;
        const nextAvail = dims.h - m.padY - 2;
        mh.box.classList.toggle("ats-autofit", !!autofit);
        const hdrH = mh.measureHtml(headerHtml, innerW, "") + (isCompactAts || autofit ? 10 : 14);
        if (isTwoColAts) {
          const sideRatio = isTwoColSidebar ? 0.30 : 0.35;
          const sideInnerW = Math.round(innerW * sideRatio) - 14;
          const mainInnerW = innerW - Math.round(innerW * sideRatio) - 18;
          const mainPag = paginateMainChunks(
            (html) => mh.measureHtml(html, mainInnerW, ""),
            mainChunks,
            firstAvail - hdrH,
            nextAvail - 28,
            m.secGap,
            m.itemGap
          );
          const sidePag = paginateMainChunks(
            (html) => mh.measureHtml(html, sideInnerW, ""),
            sideChunks,
            firstAvail - hdrH,
            nextAvail - 28,
            m.secGap,
            m.itemGap
          );
          const total = Math.max(mainPag.pages.length, sidePag.pages.length, 1);
          return { pag: mainPag, sidePag, totalPages: total, metrics: m, autofit: !!autofit };
        }
        const pag = paginateMainChunks(
          (html) => mh.measureHtml(html, innerW, ""),
          chunks,
          firstAvail - hdrH,
          nextAvail - 28,
          m.secGap,
          m.itemGap
        );
        return { pag, sidePag: null, totalPages: pag.pages.length || 1, metrics: m, autofit: !!autofit };
      };

      let result = runAtsPass(false);
      if (result.totalPages > 1 && !isCompactAts && (layout.pageTarget || "auto") !== "multipage") {
        const fitResult = runAtsPass(true);
        if (fitResult.totalPages === 1) {
          result = fitResult;
        }
      }

      const pag = result.pag;
      const sidePag = result.sidePag;
      const activeMetrics = result.metrics;
      const usedAutofit = result.autofit;

      const fontScale = safeFontScale(layout.fontScale);
      const sideMargin = safeSideMargin(layout.sideMargin);
      const root = document.createElement("div");
      root.className = `cv-sheet-root font-${fontFamily} ats-tpl-${atsTemplate} fontscale-${fontScale} margin-${sideMargin}`;
      const totalPages = result.totalPages || 1;
      const occupancyByPage = [];

      for (let p = 0; p < totalPages; p++) {
        const pageEl = document.createElement("div");
        pageEl.className = `cv-page cv-ats-page ${usedAutofit ? "ats-autofit " : ""}${paperSize === "a4" ? "paper-a4" : ""}`.trim();
        const topHtml =
          p === 0
            ? headerHtml
            : `<div class="cv-ats-p2-bar"><span><strong>${esc(personal.fullName)}</strong></span><span>${esc(L.pageWord)} ${p + 1} ${esc(L.ofWord)} ${totalPages}</span></div>`;

        if (isTwoColAts) {
          const mainSecs = (pag.pages[p] || []).map(
            (s) => `<section class="cv-ats-sec">${s.headerHtml}${s.unitHtmls.join("")}</section>`
          ).join("");
          const sideSecs = ((sidePag && sidePag.pages[p]) || []).map(
            (s) => `<section class="cv-ats-sec">${s.headerHtml}${s.unitHtmls.join("")}</section>`
          ).join("");
          pageEl.innerHTML = `
            ${topHtml}
            <div class="cv-ats-split">
              <div class="cv-ats-split-main">${mainSecs}</div>
              <div class="cv-ats-split-side">${sideSecs}</div>
            </div>`;
        } else {
          const secs = pag.pages[p] || [];
          pageEl.innerHTML = `
            ${topHtml}
            ${secs.map((s) => `<section class="cv-ats-sec">${s.headerHtml}${s.unitHtmls.join("")}</section>`).join("")}`;
        }
        root.appendChild(pageEl);
      }

      container.innerHTML = "";
      container.appendChild(root);

      const atsPageEls = root.querySelectorAll(".cv-page");
      if (totalPages === 1 && atsPageEls.length === 1 && !isTwoColAts) {
        const pEl = atsPageEls[0];
        const maxBottom = () =>
          Array.from(pEl.children).reduce((m, c) => Math.max(m, c.offsetTop + c.offsetHeight), 0);
        const secCount = pEl.querySelectorAll(".cv-ats-sec").length;
        const spare = pEl.clientHeight - activeMetrics.bottomPad - maxBottom();
        if (spare > 20 && secCount >= 3) {
          const boost = Math.min(7, Math.floor(spare / secCount));
          pEl.style.setProperty("--cv-elastic-gap", `${boost}px`);
          if (maxBottom() > pEl.clientHeight - Math.max(16, activeMetrics.bottomPad - 8)) {
            pEl.style.setProperty("--cv-elastic-gap", "0px");
          }
        }
      }

      atsPageEls.forEach((el) => {
        const children = Array.from(el.children);
        const maxY = children.reduce((m, c) => Math.max(m, c.offsetTop + c.offsetHeight), 0);
        occupancyByPage.push(Math.min(100, Math.round((maxY / el.clientHeight) * 100)));
      });

      return {
        variant: "ats",
        pages: totalPages,
        atsTemplate,
        atsTemplateName: atsInfo.name,
        geometry: isTwoColAts ? "ats-two-col" : "ats-linear",
        density: isCompactAts || usedAutofit ? "compact" : "standard",
        skillStyle: "categorized-text",
        occupancyByPage,
        overflowWarning: null,
        decisions: [
          totalPages === 1
            ? `ATS '${atsInfo.name}'${usedAutofit ? " (auto-ajuste 1 pág.)" : ""} en 1 página, texto 100% seleccionable e hipervínculos activos.`
            : `ATS '${atsInfo.name}' paginado limpiamente en ${totalPages} páginas sin cortes de secciones.`,
        ],
      };
    } finally {
      mh.destroy();
    }
  }

  function render(containerEl, payload, variant) {
    if (!containerEl || !payload || !payload.cv) return null;
    if (variant === "ats") {
      return renderAts(containerEl, payload);
    }
    return renderVisual(containerEl, payload);
  }

  global.CVRenderer = {
    render,
    renderVisual,
    renderAts,
    groupSkillsByCategory,
    PALETTES,
    FONTS,
    TEMPLATES,
    ATS_TEMPLATES,
    DEFAULT_PALETTE,
    DEFAULT_FONT,
    DEFAULT_TEMPLATE,
    DEFAULT_ATS_TEMPLATE,
    safePalette,
    safeFont,
    safeTemplate,
    safeAtsTemplate,
    templateDef,
    atsTemplateDef,
    paletteSwatch,
    fontStack,
    fontAvailable,
    setInstalledFonts,
  };
})(window);
