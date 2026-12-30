/**
 * Faz H (PH.2): Van Golu 2.5D parallax Canvas habitat scene prototype.
 * Zero external dependencies, read-only fixture consumer, accessible DOM pins.
 */

const PERIOD_YEARS = 5;
const WORLD_W = 1400;
const WORLD_H = 720;
const MIN_ZOOM = 1.0;
const MAX_ZOOM = 3.0;
const MAX_DPR = 2;

const ZONE_LABELS = {
  shore_air: "Kıyı / Hava",
  littoral: "Littoral (Kıyı Sığlığı)",
  surface: "Su Yüzeyi",
  pelagic: "Açık Su (Pelajik)",
  benthic: "Dip / Sediment (Bentik)",
  unproven: "Bölgesi kanıtlanmamış",
};

const MENTION_LABELS = {
  presence: "Varlık (presence)",
  absence: "Yokluk (absence)",
  historical: "Tarihsel (historical)",
  introduced: "Aşılanmış (introduced)",
  laboratory: "Laboratuvar (laboratory)",
};

const ZONE_ANCHORS = {
  "env:temperature": { x: 430, y: 245 },
  "env:ph": { x: 650, y: 245 },
  "env:conductivity_salinity": { x: 870, y: 245 },
  "env:dissolved_oxygen": { x: 1090, y: 245 },
  "taxon:larus_armenicus": { x: 250, y: 120 },
  "feature:phragmites_australis": { x: 205, y: 280 },
  "taxon:notonecta_viridis": { x: 325, y: 318 },
  "taxon:alburnus_tarichi": { x: 690, y: 420 },
  "trait:no_winter_freeze": { x: 540, y: 205 },
  "feature:microbialite": { x: 965, y: 560 },
  "taxon:arctodiaptomus_spinosus": { x: 615, y: 595 },
};

const CAMERA_STOPS = {
  shore: { panX: -260, panY: -40, zoom: 1.45 },
  surface: { panX: 0, panY: -20, zoom: 1.25 },
  pelagic: { panX: 60, panY: 75, zoom: 1.45 },
  benthic: { panX: 160, panY: 190, zoom: 1.65 },
  unproven: { panX: 0, panY: 0, zoom: 1.0 },
};

const SEASON_THEMES = {
  neutral: {
    skyTop: "#cde6ee",
    skyBottom: "#eef6f8",
    farMtn: "#6e8e9d",
    midMtn: "#486b7a",
    shore: "#8f8368",
    reed: "#4e7a52",
    waterTop: "rgba(38, 129, 143, 0.78)",
    waterMid: "rgba(18, 86, 102, 0.90)",
    waterDeep: "rgba(8, 47, 58, 0.97)",
    sunGlow: "rgba(255, 250, 224, 0.45)",
    snowCaps: false,
  },
  spring: {
    skyTop: "#bee4f2",
    skyBottom: "#e8f6fa",
    farMtn: "#7398a4",
    midMtn: "#557d6e",
    shore: "#788f59",
    reed: "#47924e",
    waterTop: "rgba(43, 146, 156, 0.76)",
    waterMid: "rgba(20, 96, 110, 0.89)",
    waterDeep: "rgba(9, 53, 64, 0.97)",
    sunGlow: "rgba(255, 252, 232, 0.50)",
    snowCaps: true,
  },
  summer: {
    skyTop: "#9fd6ec",
    skyBottom: "#fef6dc",
    farMtn: "#7e95a6",
    midMtn: "#6a7b63",
    shore: "#a89262",
    reed: "#5d8746",
    waterTop: "rgba(44, 154, 165, 0.72)",
    waterMid: "rgba(19, 102, 118, 0.88)",
    waterDeep: "rgba(7, 50, 62, 0.97)",
    sunGlow: "rgba(255, 240, 175, 0.65)",
    snowCaps: false,
  },
  autumn: {
    skyTop: "#b6ccd8",
    skyBottom: "#f5dec4",
    farMtn: "#767e8b",
    midMtn: "#6f695b",
    shore: "#9c7e54",
    reed: "#b68739",
    waterTop: "rgba(44, 118, 132, 0.80)",
    waterMid: "rgba(21, 78, 95, 0.91)",
    waterDeep: "rgba(10, 44, 56, 0.97)",
    sunGlow: "rgba(255, 215, 160, 0.45)",
    snowCaps: false,
  },
  winter: {
    skyTop: "#89b4cf",
    skyBottom: "#ddecf4",
    farMtn: "#6f8799",
    midMtn: "#556c7d",
    shore: "#c6d2d8",
    reed: "#7c7763",
    waterTop: "rgba(33, 108, 128, 0.82)",
    waterMid: "rgba(16, 72, 92, 0.92)",
    waterDeep: "rgba(7, 39, 52, 0.98)",
    sunGlow: "rgba(235, 248, 255, 0.40)",
    snowCaps: true,
  },
};

const LAYER_LABELS = {
  temperature: { title: "Sıcaklık", unit: "°C", color: [208, 104, 52] },
  ph: { title: "pH", unit: "", color: [22, 128, 140] },
  conductivity_salinity: { title: "İletkenlik / Tuzluluk", unit: "mS/cm", color: [48, 134, 96] },
  dissolved_oxygen: { title: "Çözünmüş Oksijen", unit: "g/m³", color: [46, 108, 178] },
};

function clearChildren(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function createFishSprite() {
  const c = document.createElement("canvas");
  c.width = 160;
  c.height = 72;
  const g = c.getContext("2d");
  // Tail fin
  g.fillStyle = "#5d859c";
  g.beginPath();
  g.moveTo(28, 36);
  g.lineTo(6, 18);
  g.lineTo(14, 36);
  g.lineTo(6, 54);
  g.closePath();
  g.fill();
  // Dorsal fin
  g.fillStyle = "#4c7288";
  g.beginPath();
  g.moveTo(74, 21);
  g.lineTo(94, 8);
  g.lineTo(102, 22);
  g.closePath();
  g.fill();
  // Ventral fin
  g.beginPath();
  g.moveTo(76, 48);
  g.lineTo(68, 60);
  g.lineTo(86, 50);
  g.closePath();
  g.fill();
  // Shaded body
  const grad = g.createLinearGradient(0, 18, 0, 54);
  grad.addColorStop(0, "#24546b");
  grad.addColorStop(0.42, "#87b5c7");
  grad.addColorStop(0.75, "#e6f2f5");
  grad.addColorStop(1, "#b4cdd6");
  g.fillStyle = grad;
  g.beginPath();
  g.moveTo(26, 36);
  g.quadraticCurveTo(75, 11, 142, 34);
  g.quadraticCurveTo(146, 36, 142, 39);
  g.quadraticCurveTo(75, 59, 26, 36);
  g.closePath();
  g.fill();
  // Lateral iridescent sheen
  g.strokeStyle = "rgba(255, 255, 255, 0.55)";
  g.lineWidth = 1.5;
  g.beginPath();
  g.moveTo(40, 35);
  g.quadraticCurveTo(85, 31, 126, 35);
  g.stroke();
  // Eye
  g.fillStyle = "#082f3a";
  g.beginPath();
  g.arc(129, 32, 3.2, 0, Math.PI * 2);
  g.fill();
  g.fillStyle = "#ffffff";
  g.beginPath();
  g.arc(130, 31, 1.1, 0, Math.PI * 2);
  g.fill();
  return c;
}

function createGullSprite() {
  const c = document.createElement("canvas");
  c.width = 112;
  c.height = 56;
  const g = c.getContext("2d");
  // Wings shaded grey-white with dark tips
  g.fillStyle = "#d9e3e8";
  g.beginPath();
  g.moveTo(56, 30);
  g.quadraticCurveTo(30, 6, 8, 22);
  g.quadraticCurveTo(30, 22, 50, 34);
  g.closePath();
  g.fill();
  g.beginPath();
  g.moveTo(58, 30);
  g.quadraticCurveTo(82, 8, 104, 24);
  g.quadraticCurveTo(82, 23, 62, 34);
  g.closePath();
  g.fill();
  // Wing tips
  g.fillStyle = "#2b3942";
  g.beginPath();
  g.moveTo(16, 17);
  g.lineTo(6, 22);
  g.lineTo(18, 22);
  g.closePath();
  g.fill();
  g.beginPath();
  g.moveTo(96, 19);
  g.lineTo(106, 24);
  g.lineTo(94, 24);
  g.closePath();
  g.fill();
  // Body
  g.fillStyle = "#ffffff";
  g.beginPath();
  g.ellipse(56, 34, 17, 6.5, 0, 0, Math.PI * 2);
  g.fill();
  // Yellow beak
  g.fillStyle = "#e09d2c";
  g.beginPath();
  g.moveTo(72, 33);
  g.lineTo(82, 35);
  g.lineTo(72, 37);
  g.closePath();
  g.fill();
  return c;
}

function createMicrobialiteSprite() {
  const c = document.createElement("canvas");
  c.width = 160;
  c.height = 190;
  const g = c.getContext("2d");
  const towers = [
    { x: 42, w: 32, h: 118 },
    { x: 80, w: 40, h: 162 },
    { x: 118, w: 28, h: 96 },
  ];
  for (const t of towers) {
    const grad = g.createLinearGradient(t.x - t.w / 2, 185 - t.h, t.x + t.w / 2, 185);
    grad.addColorStop(0, "#9ab0a7");
    grad.addColorStop(0.55, "#617873");
    grad.addColorStop(1, "#324445");
    g.fillStyle = grad;
    g.beginPath();
    g.moveTo(t.x - t.w / 2, 185);
    g.lineTo(t.x - t.w * 0.34, 185 - t.h + 18);
    g.quadraticCurveTo(t.x, 185 - t.h - 4, t.x + t.w * 0.34, 185 - t.h + 18);
    g.lineTo(t.x + t.w / 2, 185);
    g.closePath();
    g.fill();
    // Carbonate ridge highlights
    g.strokeStyle = "rgba(218, 236, 229, 0.35)";
    g.lineWidth = 2;
    for (let y = 185 - t.h + 26; y < 175; y += 22) {
      g.beginPath();
      g.moveTo(t.x - t.w * 0.25, y);
      g.quadraticCurveTo(t.x, y - 5, t.x + t.w * 0.25, y);
      g.stroke();
    }
  }
  return c;
}

function createBuoySprite() {
  const c = document.createElement("canvas");
  c.width = 48;
  c.height = 64;
  const g = c.getContext("2d");
  // Mast
  g.strokeStyle = "#172b32";
  g.lineWidth = 2.5;
  g.beginPath();
  g.moveTo(24, 34);
  g.lineTo(24, 10);
  g.stroke();
  // Solar beacon
  g.fillStyle = "#f2b840";
  g.beginPath();
  g.arc(24, 10, 4.5, 0, Math.PI * 2);
  g.fill();
  // Shaded float hull
  const grad = g.createLinearGradient(10, 32, 38, 48);
  grad.addColorStop(0, "#f5f7f8");
  grad.addColorStop(1, "#9eb8be");
  g.fillStyle = grad;
  g.beginPath();
  g.roundRect(10, 32, 28, 14, 5);
  g.fill();
  g.strokeStyle = "#082f3a";
  g.lineWidth = 1.5;
  g.stroke();
  return c;
}

function createSmallOrganismSprite(kind) {
  const c = document.createElement("canvas");
  c.width = 56;
  c.height = 56;
  const g = c.getContext("2d");
  g.fillStyle = kind === "copepod" ? "#c2e0e3" : "#436b64";
  g.beginPath();
  g.ellipse(28, 28, 12, 7, -0.2, 0, Math.PI * 2);
  g.fill();
  g.strokeStyle = kind === "copepod" ? "#eef9fa" : "#1c3633";
  g.lineWidth = 1.5;
  g.beginPath();
  g.moveTo(16, 28);
  g.lineTo(6, 20);
  g.moveTo(16, 30);
  g.lineTo(6, 36);
  g.moveTo(38, 24);
  g.lineTo(48, 16);
  g.moveTo(38, 32);
  g.lineTo(48, 38);
  g.stroke();
  return c;
}

function initHabitatScene() {
  const dataEl = document.getElementById("habitat-data");
  const canvas = document.getElementById("habitat-canvas");
  const viewport = document.getElementById("hab-viewport");
  const pinsRoot = document.getElementById("habitat-pins");
  const unprovenItems = document.getElementById("habitat-unproven-items");
  const stageLayout = document.querySelector(".hab-stage-layout");
  const drawer = document.getElementById("entity-drawer");
  if (!dataEl || !canvas || !viewport || !pinsRoot || !drawer) return;

  const data = JSON.parse(dataEl.textContent);
  const ctx = canvas.getContext("2d");
  const sprites = {
    fish: createFishSprite(),
    gull: createGullSprite(),
    microbialite: createMicrobialiteSprite(),
    buoy: createBuoySprite(),
    copepod: createSmallOrganismSprite("copepod"),
    bug: createSmallOrganismSprite("bug"),
  };

  const reduceMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  const state = {
    panX: 0,
    panY: 0,
    zoom: 1.0,
    targetPanX: 0,
    targetPanY: 0,
    targetZoom: 1.0,
    paused: reduceMotionQuery.matches,
    reducedMotion: reduceMotionQuery.matches,
    layer: "none",
    periodIndex: 0,
    season: "neutral",
    selectedKey: null,
    timeSec: 0,
    isVisible: true,
    isTabActive: !document.hidden,
    rafId: null,
    lastFrameMs: 0,
    lastTriggerBtn: null,
    viewW: 960,
    viewH: 480,
  };

  function measureViewport() {
    const rect = viewport.getBoundingClientRect();
    state.viewW = Math.max(300, Math.floor(rect.width));
    state.viewH = Math.max(260, Math.floor(rect.height));
  }

  const particles = Array.from({ length: 42 }, (_, idx) => ({
    x: ((idx * 173) % (WORLD_W - 220)) + 200,
    y: 265 + ((idx * 89) % 340),
    r: 1.2 + (idx % 3) * 0.7,
    speed: 6 + (idx % 5) * 3,
  }));

  const pinButtons = new Map();
  const byMeasurementId = new Map(data.measurements.map((m) => [m.id, m]));
  const entitiesByKey = new Map(data.entities.map((e) => [e.key, e]));

  function buildPins() {
    clearChildren(pinsRoot);
    if (unprovenItems) clearChildren(unprovenItems);
    for (const ent of data.entities) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = ent.kind === "trait" ? "hab-pin hab-pin-trait" : "hab-pin";
      btn.dataset.entityKey = ent.key;
      btn.setAttribute("aria-expanded", "false");
      const icon =
        ent.badge === "samandira"
          ? "🌡️"
          : ent.badge === "gozlem"
            ? "📍"
            : ent.badge === "olgu"
              ? "✦"
              : "📖";
      const label = ent.is_placeholder ? `${icon} ${ent.name_tr} (Örnek)` : `${icon} ${ent.name_tr}`;
      btn.textContent = label;
      btn.addEventListener("click", () => openEntityDrawer(ent.key, btn));
      pinButtons.set(ent.key, btn);
      if (ent.zone === "unproven" && unprovenItems) {
        unprovenItems.appendChild(btn);
      } else {
        pinsRoot.appendChild(btn);
      }
    }
  }

  function computeLayerStats() {
    if (state.layer === "none") return null;
    const meta = LAYER_LABELS[state.layer];
    const propFilter =
      state.layer === "conductivity_salinity"
        ? new Set(["conductivity", "salinity"])
        : new Set([state.layer]);
    const period = state.periodIndex > 0 ? data.periods[state.periodIndex - 1] : null;
    const seasonActive = state.season !== "neutral";

    let totalRows = 0;
    let unknownSeasonCount = 0;
    const matched = [];
    for (const row of data.measurements) {
      if (!propFilter.has(row.property_key)) continue;
      totalRows += 1;
      if (period) {
        const y = row.time_start ? parseInt(String(row.time_start).slice(0, 4), 10) : NaN;
        if (!Number.isFinite(y) || y < period.start || y > period.end) continue;
      }
      if (seasonActive && row.time_precision !== "month" && row.time_precision !== "day") {
        unknownSeasonCount += 1;
        continue;
      }
      matched.push(row);
    }

    const papers = new Set(matched.map((r) => r.paper_id));
    const vals = matched.map((r) => Number(r.value_si)).filter(Number.isFinite);
    const minVal = vals.length ? Math.min(...vals) : null;
    const maxVal = vals.length ? Math.max(...vals) : null;
    const distinctRounded = new Set(vals.map((v) => v.toFixed(3)));
    const hasConflict = papers.size > 1 && distinctRounded.size > 1;

    return {
      meta,
      period,
      seasonActive,
      totalRows,
      matched,
      paperCount: papers.size,
      conflictCount: hasConflict ? distinctRounded.size : 0,
      agreedCount: !hasConflict && papers.size > 0 ? papers.size : 0,
      minVal,
      maxVal,
      unknownSeasonCount,
      sparse: state.layer === "dissolved_oxygen",
    };
  }

  function updateLayerStatusBar() {
    const statusBar = document.getElementById("hab-layer-status");
    if (!statusBar) return;
    const stats = computeLayerStats();
    if (!stats) {
      statusBar.hidden = true;
      clearChildren(statusBar);
      return;
    }
    statusBar.hidden = false;
    clearChildren(statusBar);
    statusBar.appendChild(el("span", "hab-badge hab-badge-spatial", "Uzamsal dağılım değildir"));

    if (stats.matched.length === 0) {
      const msg = stats.period
        ? `${stats.meta.title} (${stats.period.label}): Bu dönemde ölçüm yok.`
        : `${stats.meta.title}: Bu anlık görüntüde ölçüm yok (0 kaynak).`;
      statusBar.appendChild(el("strong", "", msg));
    } else {
      const unitTxt = stats.meta.unit ? ` ${stats.meta.unit}` : "";
      const rangeTxt =
        stats.minVal === stats.maxVal
          ? `${stats.minVal}${unitTxt}`
          : `${stats.minVal}–${stats.maxVal}${unitTxt}`;
      const conflictTxt =
        stats.conflictCount > 0
          ? `${stats.paperCount} kaynak · ${stats.conflictCount} çelişkili değer (çizgili tarama)`
          : `${stats.paperCount} kaynak · uyumlu`;
      statusBar.appendChild(el("strong", "", `${stats.meta.title}: ${rangeTxt} · ${conflictTxt}`));
    }
    if (stats.sparse) {
      statusBar.appendChild(el("span", "hab-badge hab-badge-proto", "Seyrek veri uyarısı"));
    }
    if (stats.seasonActive && stats.unknownSeasonCount > 0) {
      statusBar.appendChild(
        el("span", "p04-muted", `Mevsimi bilinmiyor: ${stats.unknownSeasonCount} ölçüm`)
      );
    }
  }

  function clampCamera(panX, panY, zoom) {
    const z = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, zoom));
    const maxPanX = 360 * z;
    const maxPanY = 210 * z;
    return {
      panX: Math.max(-maxPanX, Math.min(maxPanX, panX)),
      panY: Math.max(-maxPanY, Math.min(maxPanY, panY)),
      zoom: z,
    };
  }

  function worldToScreen(wx, wy, width, height) {
    const baseScale = Math.max(width / WORLD_W, height / WORLD_H);
    const scale = baseScale * state.zoom;
    const sx = (wx - WORLD_W / 2 - state.panX) * scale + width / 2;
    const sy = (wy - WORLD_H / 2 - state.panY) * scale + height / 2;
    return { x: sx, y: sy, scale };
  }

  function drawScene() {
    const w = state.viewW;
    const h = state.viewH;
    const dpr = Math.min(window.devicePixelRatio || 1, MAX_DPR);
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
    }

    ctx.save();
    ctx.scale(dpr, dpr);

    const theme = SEASON_THEMES[state.season] || SEASON_THEMES.neutral;
    const baseScale = Math.max(w / WORLD_W, h / WORLD_H);
    const camScale = baseScale * state.zoom;
    const camShiftX = -state.panX * camScale;
    const camShiftY = -state.panY * camScale;
    const centerX = w / 2;
    const centerY = h / 2;

    // 1. Sky
    const skyGrad = ctx.createLinearGradient(0, 0, 0, h * 0.45);
    skyGrad.addColorStop(0, theme.skyTop);
    skyGrad.addColorStop(1, theme.skyBottom);
    ctx.fillStyle = skyGrad;
    ctx.fillRect(0, 0, w, h);

    // Sun glow
    ctx.fillStyle = theme.sunGlow;
    ctx.beginPath();
    ctx.arc(w * 0.72 + camShiftX * 0.08, h * 0.14 + camShiftY * 0.08, 70 * state.zoom, 0, Math.PI * 2);
    ctx.fill();

    // 2. Far volcanic Nemrut & Suphan silhouette (0.18x parallax)
    const farX = centerX + camShiftX * 0.18;
    const farY = centerY + camShiftY * 0.18;
    ctx.fillStyle = theme.farMtn;
    ctx.beginPath();
    ctx.moveTo(-200, h);
    ctx.lineTo(farX - 750 * camScale, farY - 115 * camScale);
    ctx.lineTo(farX - 510 * camScale, farY - 210 * camScale);
    ctx.lineTo(farX - 240 * camScale, farY - 140 * camScale);
    ctx.lineTo(farX + 120 * camScale, farY - 230 * camScale);
    ctx.lineTo(farX + 460 * camScale, farY - 148 * camScale);
    ctx.lineTo(farX + 820 * camScale, farY - 185 * camScale);
    ctx.lineTo(w + 200, h);
    ctx.closePath();
    ctx.fill();

    if (theme.snowCaps) {
      ctx.fillStyle = "rgba(255, 255, 255, 0.75)";
      for (const [px, py] of [
        [farX - 510 * camScale, farY - 210 * camScale],
        [farX + 120 * camScale, farY - 230 * camScale],
      ]) {
        ctx.beginPath();
        ctx.moveTo(px, py);
        ctx.lineTo(px - 34 * camScale, py + 24 * camScale);
        ctx.lineTo(px + 34 * camScale, py + 24 * camScale);
        ctx.closePath();
        ctx.fill();
      }
    }

    // 3. Mid volcanic shore & littoral shelf (0.45x / 1.0x world space)
    ctx.save();
    ctx.translate(centerX + camShiftX, centerY + camShiftY);
    ctx.scale(camScale, camScale);
    ctx.translate(-WORLD_W / 2, -WORLD_H / 2);

    // Water body (always ice-free in winter for Van!)
    const waterTopY = 232;
    const waterGrad = ctx.createLinearGradient(0, waterTopY, 0, WORLD_H);
    waterGrad.addColorStop(0, theme.waterTop);
    waterGrad.addColorStop(0.42, theme.waterMid);
    waterGrad.addColorStop(1, theme.waterDeep);
    ctx.fillStyle = waterGrad;
    ctx.fillRect(0, waterTopY, WORLD_W, WORLD_H - waterTopY);

    // Honest measurement layer overlay
    const stats = computeLayerStats();
    if (stats) {
      if (stats.matched.length === 0) {
        ctx.fillStyle = "rgba(128, 138, 142, 0.55)";
        ctx.fillRect(0, waterTopY, WORLD_W, WORLD_H - waterTopY);
      } else {
        const [r, g, b] = stats.meta.color;
        ctx.fillStyle = `rgba(${r}, ${g}, ${b}, 0.34)`;
        ctx.fillRect(0, waterTopY, WORLD_W, WORLD_H - waterTopY);
        if (stats.conflictCount > 0) {
          ctx.strokeStyle = "rgba(255, 240, 230, 0.34)";
          ctx.lineWidth = 3;
          for (let sx = -WORLD_H; sx < WORLD_W + WORLD_H; sx += 26) {
            ctx.beginPath();
            ctx.moveTo(sx, waterTopY);
            ctx.lineTo(sx - 240, WORLD_H);
            ctx.stroke();
          }
        }
      }
    }

    // Diagonal light rays
    const rayAlpha = state.season === "summer" ? 0.14 : 0.08;
    ctx.fillStyle = `rgba(235, 252, 255, ${rayAlpha})`;
    for (let i = 0; i < 4; i += 1) {
      const rx = 380 + i * 210 + Math.sin(state.timeSec * 0.4 + i) * 14;
      ctx.beginPath();
      ctx.moveTo(rx, waterTopY);
      ctx.lineTo(rx + 65, waterTopY);
      ctx.lineTo(rx + 185, WORLD_H - 120);
      ctx.lineTo(rx + 75, WORLD_H - 120);
      ctx.closePath();
      ctx.fill();
    }

    // Wave ribbon at surface
    ctx.strokeStyle = "rgba(255, 255, 255, 0.65)";
    ctx.lineWidth = 2.4;
    ctx.beginPath();
    for (let x = 230; x <= WORLD_W; x += 28) {
      const waveY = waterTopY + Math.sin(x * 0.03 + state.timeSec * 2.0) * 3.2;
      if (x === 230) ctx.moveTo(x, waveY);
      else ctx.lineTo(x, waveY);
    }
    ctx.stroke();

    // Suspended pelagic motes
    ctx.fillStyle = "rgba(232, 248, 250, 0.42)";
    for (const p of particles) {
      const px = ((p.x + state.timeSec * p.speed) % (WORLD_W - 220)) + 200;
      const py = p.y + Math.sin(state.timeSec + p.x) * 4;
      ctx.beginPath();
      ctx.arc(px, py, p.r, 0, Math.PI * 2);
      ctx.fill();
    }

    // Sculpted littoral bank and benthic lakebed
    ctx.fillStyle = theme.shore;
    ctx.beginPath();
    ctx.moveTo(0, 175);
    ctx.quadraticCurveTo(190, 215, 290, 285);
    ctx.quadraticCurveTo(420, 395, 590, 620);
    ctx.lineTo(WORLD_W, 635);
    ctx.lineTo(WORLD_W, WORLD_H);
    ctx.lineTo(0, WORLD_H);
    ctx.closePath();
    ctx.fill();

    // Littoral reeds
    ctx.strokeStyle = theme.reed;
    ctx.lineWidth = 3.2;
    for (let i = 0; i < 11; i += 1) {
      const rx = 165 + i * 11;
      const sway = Math.sin(state.timeSec * 1.4 + i) * 3.5;
      ctx.beginPath();
      ctx.moveTo(rx, 295);
      ctx.quadraticCurveTo(rx + sway * 0.5, 242, rx + sway, 200 + (i % 3) * 8);
      ctx.stroke();
    }

    // Benthic Microbialites
    ctx.drawImage(sprites.microbialite, 885, 468, 160, 190);

    // Floating measurement buoys
    for (const key of [
      "env:temperature",
      "env:ph",
      "env:conductivity_salinity",
      "env:dissolved_oxygen",
    ]) {
      const pos = ZONE_ANCHORS[key];
      const bob = Math.sin(state.timeSec * 1.8 + pos.x * 0.01) * 3;
      ctx.drawImage(sprites.buoy, pos.x - 24, pos.y - 34 + bob, 48, 64);
    }

    // Idle organism motion within zone bounds
    const gullPos = ZONE_ANCHORS["taxon:larus_armenicus"];
    const gullX = gullPos.x + Math.sin(state.timeSec * 0.5) * 35;
    const gullY = gullPos.y + Math.cos(state.timeSec * 0.9) * 8;
    ctx.drawImage(sprites.gull, gullX - 56, gullY - 28, 112, 56);

    const fishPos = ZONE_ANCHORS["taxon:alburnus_tarichi"];
    const fishX = fishPos.x + Math.sin(state.timeSec * 0.65) * 55;
    const fishY = fishPos.y + Math.sin(state.timeSec * 1.2) * 10;
    ctx.drawImage(sprites.fish, fishX - 80, fishY - 36, 160, 72);

    const bugPos = ZONE_ANCHORS["taxon:notonecta_viridis"];
    ctx.drawImage(sprites.bug, bugPos.x - 22, bugPos.y - 22 + Math.sin(state.timeSec * 1.4) * 3, 44, 44);

    const copPos = ZONE_ANCHORS["taxon:arctodiaptomus_spinosus"];
    ctx.drawImage(sprites.copepod, copPos.x - 22, copPos.y - 22 + Math.cos(state.timeSec * 1.3) * 4, 44, 44);

    ctx.restore();
    ctx.restore();

    // Update projected DOM button coordinates
    for (const [key, anchor] of Object.entries(ZONE_ANCHORS)) {
      const btn = pinButtons.get(key);
      if (!btn) continue;
      let ax = anchor.x;
      let ay = anchor.y;
      if (key === "taxon:alburnus_tarichi") {
        ax += Math.sin(state.timeSec * 0.65) * 55;
        ay += Math.sin(state.timeSec * 1.2) * 10;
      } else if (key === "taxon:larus_armenicus") {
        ax += Math.sin(state.timeSec * 0.5) * 35;
        ay += Math.cos(state.timeSec * 0.9) * 8;
      }
      const pt = worldToScreen(ax, ay, w, h);
      const visible = pt.x >= -20 && pt.x <= w + 20 && pt.y >= -20 && pt.y <= h + 20;
      btn.style.transform = `translate3d(${pt.x.toFixed(1)}px, ${pt.y.toFixed(1)}px, 0) translate(-50%, -50%)`;
      btn.style.opacity = visible ? "1" : "0";
      btn.style.pointerEvents = visible ? "auto" : "none";
    }
  }

  function openEntityDrawer(key, triggerBtn) {
    const ent = entitiesByKey.get(key);
    if (!ent) return;
    state.selectedKey = key;
    state.lastTriggerBtn = triggerBtn || null;
    for (const [k, btn] of pinButtons.entries()) {
      btn.setAttribute("aria-expanded", k === key ? "true" : "false");
    }

    const eyebrow = document.getElementById("drawer-eyebrow");
    const title = document.getElementById("drawer-title");
    const sci = document.getElementById("drawer-sci");
    const stamps = document.getElementById("drawer-stamps");
    const summary = document.getElementById("drawer-summary");
    const conflicts = document.getElementById("drawer-conflicts");
    const body = document.getElementById("drawer-body");
    const license = document.getElementById("drawer-license");

    eyebrow.textContent = `${ZONE_LABELS[ent.zone] || ent.zone} · ${ent.badge_label}`;
    title.textContent = ent.name_tr;
    sci.textContent = ent.scientific_name || "";
    clearChildren(stamps);
    if (ent.is_placeholder) {
      stamps.appendChild(el("span", "hab-badge hab-badge-proto", ent.stamp));
    }
    if (ent.sparse) {
      stamps.appendChild(el("span", "hab-badge hab-badge-proto", "Seyrek veri"));
    }
    summary.textContent = ent.summary || "";

    clearChildren(conflicts);
    clearChildren(body);

    if (ent.kind === "environment") {
      const rows = (ent.measurement_ids || [])
        .map((id) => byMeasurementId.get(id))
        .filter(Boolean);
      const paperCount = new Set(rows.map((r) => r.paper_id)).size;
      const distinctVals = new Set(rows.map((r) => Number(r.value_si).toFixed(3)));
      if (paperCount > 1 && distinctVals.size > 1) {
        conflicts.hidden = false;
        conflicts.textContent = `${paperCount} kaynak · ${distinctVals.size} farklı değer (çelişki — ortalanmaz)`;
      } else {
        conflicts.hidden = true;
      }

      body.appendChild(el("h3", "", `Kanıtlı ölçümler (${rows.length})`));
      if (!rows.length) {
        body.appendChild(el("p", "p04-muted", "Bu özellik için birim–özellik kapısını geçen ölçüm yok."));
      }
      for (const row of rows) {
        body.appendChild(renderEvidenceCard(row, "presence"));
      }
    } else {
      const evRows = ent.evidence_rows || [];
      const presence = evRows.filter((r) => (r.mention_type || "presence") === "presence");
      const others = evRows.filter((r) => (r.mention_type || "presence") !== "presence");
      if (presence.length && others.some((r) => r.mention_type === "absence")) {
        conflicts.hidden = false;
        conflicts.textContent = `${evRows.length} kaynak · varlık ve yokluk satırları ayrı gösteriliyor`;
      } else {
        conflicts.hidden = true;
      }

      if (presence.length) {
        body.appendChild(el("h3", "", `Kanıt / Varlık satırları (${presence.length})`));
        for (const row of presence) body.appendChild(renderEvidenceCard(row, "presence"));
      }
      if (others.length) {
        body.appendChild(el("h3", "", `Diğer anma türleri (${others.length})`));
        for (const row of others) body.appendChild(renderEvidenceCard(row, row.mention_type));
      }
      if (ent.weak_links && ent.weak_links.length) {
        body.appendChild(el("h3", "", "Zayıf bağlar (same_paper — sahnede çizilmez)"));
        for (const wl of ent.weak_links) {
          const card = el("div", "hab-evidence-card");
          card.appendChild(el("strong", "", wl.title));
          card.appendChild(el("p", "p04-muted", wl.note));
          body.appendChild(card);
        }
      }
      if (ent.other_waters && ent.other_waters.length) {
        body.appendChild(el("h3", "", "Başka sularda da anılıyor"));
        for (const ow of ent.other_waters) {
          const p = el("p", "p04-muted");
          p.textContent = `${ow.name_tr} (su varlığı #${ow.id})`;
          body.appendChild(p);
        }
      }
    }

    license.textContent = `Lisans: ${ent.license_id || "—"} · Atıf: ${ent.attribution || ""}`;
    drawer.hidden = false;
    if (stageLayout) stageLayout.classList.add("drawer-open");
    measureViewport();
    drawScene();
    document.getElementById("drawer-close").focus();
  }

  function renderEvidenceCard(row, mentionType) {
    const card = el("div", "hab-evidence-card");
    const head = el("div", "");
    const title = row.property_key
      ? `${row.value} ${row.unit_raw} (${row.time_start || "tarihsiz"})`
      : MENTION_LABELS[mentionType] || mentionType;
    head.appendChild(el("strong", "", title));
    card.appendChild(head);

    if (row.title) {
      card.appendChild(el("div", "", row.title));
    }
    const quote = el("blockquote", "", row.quote_span || "");
    card.appendChild(quote);

    const meta = el("div", "hab-evidence-meta");
    meta.appendChild(el("span", "", `Sayfa ${row.page_no}`));
    meta.appendChild(el("span", "", `Yöntem: ${row.extraction_method || "-"}`));
    if (row.source_url) {
      const link = document.createElement("a");
      link.href = row.source_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = `Kanıtı aç (s.${row.page_no})`;
      meta.appendChild(link);
    }
    card.appendChild(meta);
    return card;
  }

  function closeDrawer() {
    drawer.hidden = true;
    if (stageLayout) stageLayout.classList.remove("drawer-open");
    measureViewport();
    drawScene();
    for (const btn of pinButtons.values()) {
      btn.setAttribute("aria-expanded", "false");
    }
    if (state.lastTriggerBtn) {
      state.lastTriggerBtn.focus();
    }
    state.selectedKey = null;
  }

  function canRunLoop() {
    return !state.paused && !state.reducedMotion && state.isVisible && state.isTabActive;
  }

  function syncLoop() {
    if (canRunLoop()) {
      if (state.rafId === null) {
        state.lastFrameMs = performance.now();
        state.rafId = requestAnimationFrame(tick);
      }
    } else if (state.rafId !== null) {
      cancelAnimationFrame(state.rafId);
      state.rafId = null;
    }
  }

  function tick(nowMs) {
    const dt = Math.min(0.05, Math.max(0, (nowMs - state.lastFrameMs) / 1000));
    state.lastFrameMs = nowMs;
    state.timeSec += dt;
    state.panX += (state.targetPanX - state.panX) * 0.16;
    state.panY += (state.targetPanY - state.panY) * 0.16;
    state.zoom += (state.targetZoom - state.zoom) * 0.16;
    drawScene();
    if (canRunLoop()) {
      state.rafId = requestAnimationFrame(tick);
    } else {
      state.rafId = null;
    }
  }

  function applyCameraNow(panX, panY, zoom) {
    const clamped = clampCamera(panX, panY, zoom);
    state.panX = clamped.panX;
    state.panY = clamped.panY;
    state.zoom = clamped.zoom;
    state.targetPanX = clamped.panX;
    state.targetPanY = clamped.panY;
    state.targetZoom = clamped.zoom;
    drawScene();
  }

  // Toolbar toggles (progressive disclosure)
  for (const [btnId, panelId] of [
    ["btn-toggle-layer", "panel-layer"],
    ["btn-toggle-period", "panel-period"],
    ["btn-toggle-season", "panel-season"],
    ["btn-toggle-list", "habitat-list-view"],
  ]) {
    const btn = document.getElementById(btnId);
    const panel = document.getElementById(panelId);
    if (!btn || !panel) continue;
    btn.addEventListener("click", () => {
      const opening = panel.hidden;
      panel.hidden = !opening;
      btn.setAttribute("aria-expanded", opening ? "true" : "false");
    });
  }

  // Layer selection
  for (const btn of document.querySelectorAll("[data-layer]")) {
    btn.addEventListener("click", () => {
      state.layer = btn.dataset.layer || "none";
      for (const peer of document.querySelectorAll("[data-layer]")) {
        peer.setAttribute("aria-pressed", peer === btn ? "true" : "false");
      }
      updateLayerStatusBar();
      drawScene();
    });
  }

  // Season selection
  for (const btn of document.querySelectorAll("[data-season]")) {
    btn.addEventListener("click", () => {
      state.season = btn.dataset.season || "neutral";
      for (const peer of document.querySelectorAll("[data-season]")) {
        peer.setAttribute("aria-pressed", peer === btn ? "true" : "false");
      }
      updateLayerStatusBar();
      drawScene();
    });
  }

  // Period slider (5-year steps)
  const periodSlider = document.getElementById("period-slider");
  const periodReadout = document.getElementById("period-readout");
  if (periodSlider && periodReadout) {
    periodSlider.addEventListener("input", () => {
      state.periodIndex = Number(periodSlider.value) || 0;
      periodReadout.textContent =
        state.periodIndex === 0
          ? "Tüm yıllar"
          : data.periods[state.periodIndex - 1].label;
      updateLayerStatusBar();
      drawScene();
    });
  }

  // Pause, Center, Zoom, Stops
  const pauseBtn = document.getElementById("btn-pause");
  if (pauseBtn) {
    pauseBtn.setAttribute("aria-pressed", state.paused ? "true" : "false");
    pauseBtn.textContent = state.paused ? "Devam et" : "Duraklat";
    pauseBtn.addEventListener("click", () => {
      state.paused = !state.paused;
      pauseBtn.setAttribute("aria-pressed", state.paused ? "true" : "false");
      pauseBtn.textContent = state.paused ? "Devam et" : "Duraklat";
      syncLoop();
      drawScene();
    });
  }

  document.getElementById("btn-center")?.addEventListener("click", () => {
    applyCameraNow(0, 0, 1.0);
  });
  document.getElementById("btn-zoom-in")?.addEventListener("click", () => {
    applyCameraNow(state.panX, state.panY, state.zoom + 0.35);
  });
  document.getElementById("btn-zoom-out")?.addEventListener("click", () => {
    applyCameraNow(state.panX, state.panY, state.zoom - 0.35);
  });

  for (const btn of document.querySelectorAll("[data-stop]")) {
    btn.addEventListener("click", () => {
      const stop = CAMERA_STOPS[btn.dataset.stop];
      if (!stop) return;
      applyCameraNow(stop.panX, stop.panY, stop.zoom);
    });
  }

  // List-view buttons open the same drawer
  for (const btn of document.querySelectorAll(".hab-list-entity-btn")) {
    btn.addEventListener("click", () => {
      openEntityDrawer(btn.dataset.entityKey, btn);
    });
  }

  document.getElementById("drawer-close")?.addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && !drawer.hidden) {
      closeDrawer();
    }
  });

  // Pointer drag & wheel zoom on viewport
  let dragStart = null;
  viewport.addEventListener("pointerdown", (ev) => {
    if (ev.target.closest("button")) return;
    dragStart = { x: ev.clientX, y: ev.clientY, panX: state.panX, panY: state.panY };
  });
  window.addEventListener("pointermove", (ev) => {
    if (!dragStart) return;
    const dx = ev.clientX - dragStart.x;
    const dy = ev.clientY - dragStart.y;
    applyCameraNow(dragStart.panX - dx / state.zoom, dragStart.panY - dy / state.zoom, state.zoom);
  });
  window.addEventListener("pointerup", () => {
    dragStart = null;
  });
  viewport.addEventListener(
    "wheel",
    (ev) => {
      ev.preventDefault();
      const delta = ev.deltaY < 0 ? 0.18 : -0.18;
      applyCameraNow(state.panX, state.panY, state.zoom + delta);
    },
    { passive: false }
  );
  viewport.addEventListener("keydown", (ev) => {
    const step = 45 / state.zoom;
    if (ev.key === "ArrowLeft") applyCameraNow(state.panX - step, state.panY, state.zoom);
    else if (ev.key === "ArrowRight") applyCameraNow(state.panX + step, state.panY, state.zoom);
    else if (ev.key === "ArrowUp") applyCameraNow(state.panX, state.panY - step, state.zoom);
    else if (ev.key === "ArrowDown") applyCameraNow(state.panX, state.panY + step, state.zoom);
  });

  // Tab visibility, intersection observer & reduced-motion guards
  document.addEventListener("visibilitychange", () => {
    state.isTabActive = !document.hidden;
    syncLoop();
  });
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(
      (entries) => {
        state.isVisible = entries.some((entry) => entry.isIntersecting);
        syncLoop();
      },
      { threshold: 0.05 }
    ).observe(viewport);
  }
  reduceMotionQuery.addEventListener("change", (ev) => {
    state.reducedMotion = ev.matches;
    if (ev.matches) state.paused = true;
    syncLoop();
    drawScene();
  });
  if ("ResizeObserver" in window) {
    new ResizeObserver(() => {
      measureViewport();
      drawScene();
    }).observe(viewport);
  }
  window.addEventListener("resize", () => {
    measureViewport();
    drawScene();
  });

  // Read-only inspection helper for Playwright verification
  window.__HYDROINDEX_HABITAT__ = {
    isRunning: () => state.rafId !== null,
    getState: () => ({
      panX: state.panX,
      panY: state.panY,
      zoom: state.zoom,
      paused: state.paused,
      reducedMotion: state.reducedMotion,
      layer: state.layer,
      periodIndex: state.periodIndex,
      season: state.season,
      periodYears: PERIOD_YEARS,
    }),
    setCamera: (panX, panY, zoom) => applyCameraNow(panX, panY, zoom),
    measureFps: (durationMs = 400) =>
      new Promise((resolve) => {
        let frames = 0;
        const start = performance.now();
        function count() {
          frames += 1;
          const elapsed = performance.now() - start;
          if (elapsed >= durationMs) {
            resolve(Number(((frames * 1000) / elapsed).toFixed(1)));
          } else {
            requestAnimationFrame(count);
          }
        }
        requestAnimationFrame(count);
      }),
  };

  measureViewport();
  buildPins();
  drawScene();
  syncLoop();
}

initHabitatScene();
