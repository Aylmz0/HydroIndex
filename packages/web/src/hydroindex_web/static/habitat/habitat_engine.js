/**
 * Production 2.5D Sculpted Isometric Diorama Engine (Faz H: PH.9, PH.10, PH.11).
 * Renders a cached CPU heightfield terrain slab with 315-degree Lambertian
 * hillshading, cutaway earth walls, 6-layer underwater integration, glowing
 * observation nodes, dashed leader lines, and PH.3 Style (b) SVG sprites.
 */

const PERIOD_YEARS = 5;
const WORLD_W = 1380;
const WORLD_H = 780;
const GRID_N = 104;
const SLAB_TOP_X = 690;
const SLAB_TOP_Y = 162;
const HALF_W = 425;
const HALF_H = 212;
const ELEV_SCALE = 70;
const WALL_DEPTH = 58;
const MIN_ZOOM = 1.0;
const MAX_ZOOM = 3.0;
const MAX_DPR = 2;

// Unified 315-degree top-left directional light matching all PH.3 SVGs.
const LIGHT_VEC = normalizeVec3([-0.55, -0.45, 0.7]);

const PERIODS = [
  { start: 1960, end: 1964, label: "1960–1964" },
  { start: 1975, end: 1979, label: "1975–1979" },
  { start: 1995, end: 1999, label: "1995–1999" },
  { start: 2000, end: 2004, label: "2000–2004" },
  { start: 2005, end: 2009, label: "2005–2009" },
  { start: 2010, end: 2014, label: "2010–2014" },
  { start: 2015, end: 2019, label: "2015–2019" },
  { start: 2020, end: 2024, label: "2020–2024" },
];

const ZONE_LABELS = {
  shore_air: "Kıyı / Hava",
  littoral: "Littoral (Kıyı Sığlığı)",
  surface: "Su Yüzeyi",
  pelagic: "Açık Su (Pelajik)",
  benthic: "Dip / Sediment (Bentik)",
  basin: "Havza / Karasal Çevre",
  unproven: "Bölgesi kanıtlanmamış",
};

// Locked 2.5D layer contract (#29): L1 su kolonu, L2 kıyı kuşağı, L3 havza.
const ATLAS_LAYER_ZONES = {
  L1: ["surface", "pelagic", "benthic"],
  L2: ["shore_air", "littoral"],
  L3: ["basin"],
};
const ATLAS_LAYER_PLATES = {
  L1: "/assets/habitat/plates/layer-1-aquatic-depth.webp",
  L2: "/assets/habitat/plates/layer-2-riparian-reedbed.webp",
  L3: "/assets/habitat/plates/layer-3-terrestrial-basin.webp",
};
const ATLAS_LAYER_NOTES = {
  L1: "L1 · Yüzey / pelajik / bentik — su kolonu",
  L2: "L2 · Kıyı / hava + littoral — kıyı kuşağı",
  L3: "L3 · Havza / karasal çevre",
};

const MENTION_LABELS = {
  presence: "Varlık (presence)",
  absence: "Yokluk (absence)",
  historical: "Tarihsel (historical)",
  introduced: "Aşılanmış (introduced)",
  laboratory: "Laboratuvar (laboratory)",
};

const CAMERA_STOPS = {
  shore: { panX: -145, panY: -95, zoom: 1.55 },
  surface: { panX: 15, panY: 5, zoom: 1.35 },
  pelagic: { panX: 45, panY: 35, zoom: 1.6 },
  benthic: { panX: 30, panY: 85, zoom: 1.75 },
  unproven: { panX: 0, panY: 0, zoom: 1.0 },
};

const SEASON_THEMES = {
  neutral: {
    backdrop: "#f4f6f4",
    landSun: [147, 168, 115],
    landMid: [110, 134, 82],
    landShade: [75, 97, 56],
    ridgeSun: [130, 152, 98],
    shoreRim: [194, 185, 154],
    bedShallow: [136, 178, 170],
    bedDeep: [28, 70, 84],
    // Concept C Alpine Limnology Relief water bands (ASSETS.md section 3).
    waterShallow: "rgba(122, 196, 197, 0.34)",
    waterMid: "rgba(70, 151, 158, 0.48)",
    waterDeep: "rgba(36, 91, 99, 0.62)",
    sedimentTop: "#C9A77C",
    sedimentDeep: "#6E4B32",
    strataLit: "#B98F60",
    strataDark: "#5E4530",
    earthLeftTop: "#C9A77C",
    earthLeftBot: "#8A6242",
    earthRightTop: "#8F6A45",
    earthRightBot: "#4A3423",
    turfLipLeft: "#5d7141",
    turfLipRight: "#41522d",
    snowThreshold: 9.0,
  },
  spring: {
    backdrop: "#f4f6f4",
    landSun: [154, 180, 114],
    landMid: [115, 146, 84],
    landShade: [78, 108, 60],
    ridgeSun: [146, 169, 112],
    shoreRim: [188, 184, 154],
    bedShallow: [146, 189, 181],
    bedDeep: [34, 84, 96],
    waterShallow: "rgba(122, 196, 197, 0.40)",
    waterMid: "rgba(70, 151, 158, 0.55)",
    waterDeep: "rgba(36, 91, 99, 0.70)",
    sedimentTop: "#C9A77C",
    sedimentDeep: "#6E4B32",
    strataLit: "#BA9163",
    strataDark: "#5F4631",
    earthLeftTop: "#C9A77C",
    earthLeftBot: "#8B6343",
    earthRightTop: "#906B46",
    earthRightBot: "#4B3524",
    turfLipLeft: "#627a43",
    turfLipRight: "#43582f",
    snowThreshold: 0.66,
  },
  summer: {
    backdrop: "#f4f6f4",
    landSun: [159, 170, 108],
    landMid: [122, 136, 78],
    landShade: [82, 95, 52],
    ridgeSun: [145, 153, 101],
    shoreRim: [204, 191, 154],
    bedShallow: [148, 186, 176],
    bedDeep: [29, 77, 92],
    waterShallow: "rgba(122, 196, 197, 0.39)",
    waterMid: "rgba(70, 151, 158, 0.54)",
    waterDeep: "rgba(36, 91, 99, 0.70)",
    sedimentTop: "#C9A77C",
    sedimentDeep: "#6E4B32",
    strataLit: "#BD9465",
    strataDark: "#624832",
    earthLeftTop: "#C9A77C",
    earthLeftBot: "#8D6544",
    earthRightTop: "#926D47",
    earthRightBot: "#4D3625",
    turfLipLeft: "#697641",
    turfLipRight: "#4b572d",
    snowThreshold: 9.0,
  },
  autumn: {
    backdrop: "#f4f6f4",
    landSun: [176, 149, 92],
    landMid: [134, 113, 68],
    landShade: [88, 76, 46],
    ridgeSun: [148, 128, 86],
    shoreRim: [194, 174, 138],
    bedShallow: [134, 168, 164],
    bedDeep: [28, 69, 82],
    waterShallow: "rgba(122, 196, 197, 0.44)",
    waterMid: "rgba(70, 151, 158, 0.58)",
    waterDeep: "rgba(36, 91, 99, 0.73)",
    sedimentTop: "#C9A77C",
    sedimentDeep: "#6E4B32",
    strataLit: "#B88E5F",
    strataDark: "#5C432F",
    earthLeftTop: "#C9A77C",
    earthLeftBot: "#896241",
    earthRightTop: "#8E6944",
    earthRightBot: "#493322",
    turfLipLeft: "#78643a",
    turfLipRight: "#554629",
    snowThreshold: 9.0,
  },
  winter: {
    backdrop: "#f4f6f4",
    landSun: [149, 166, 154],
    landMid: [112, 130, 120],
    landShade: [76, 93, 88],
    ridgeSun: [196, 208, 205],
    shoreRim: [182, 190, 186],
    bedShallow: [130, 168, 168],
    bedDeep: [24, 62, 78],
    waterShallow: "rgba(122, 196, 197, 0.45)",
    waterMid: "rgba(70, 151, 158, 0.60)",
    waterDeep: "rgba(36, 91, 99, 0.76)",
    sedimentTop: "#C9A77C",
    sedimentDeep: "#6E4B32",
    strataLit: "#B58C60",
    strataDark: "#594330",
    earthLeftTop: "#C1A17A",
    earthLeftBot: "#82604A",
    earthRightTop: "#86654D",
    earthRightBot: "#453228",
    turfLipLeft: "#68786e",
    turfLipRight: "#49564f",
    snowThreshold: 0.54,
  },
};

const LAYER_META = {
  temperature: { title: "Sıcaklık", color: [204, 96, 46] },
  ph: { title: "pH", color: [22, 128, 140] },
  conductivity_salinity: { title: "İletkenlik / Tuzluluk", color: [48, 134, 96] },
  dissolved_oxygen: { title: "Çözünmüş Oksijen", color: [46, 108, 178] },
};

function normalizeVec3(v) {
  const len = Math.hypot(v[0], v[1], v[2]) || 1;
  return [v[0] / len, v[1] / len, v[2] / len];
}

function clamp(val, lo, hi) {
  return Math.max(lo, Math.min(hi, val));
}

function mixRgb(a, b, t) {
  const k = clamp(t, 0, 1);
  return [
    Math.round(a[0] + (b[0] - a[0]) * k),
    Math.round(a[1] + (b[1] - a[1]) * k),
    Math.round(a[2] + (b[2] - a[2]) * k),
  ];
}

function rgbCss(rgb, shade) {
  const s = clamp(shade, 0.56, 1.18);
  const r = clamp(Math.round(rgb[0] * s), 0, 255);
  const g = clamp(Math.round(rgb[1] * s), 0, 255);
  const b = clamp(Math.round(rgb[2] * s), 0, 255);
  return `rgb(${r},${g},${b})`;
}

function isoProject(u, v, z = 0) {
  return {
    x: SLAB_TOP_X + (u - v) * HALF_W,
    y: SLAB_TOP_Y + (u + v) * HALF_H - z * ELEV_SCALE,
  };
}

function distToSegmentSq(px, py, ax, ay, bx, by) {
  const dx = bx - ax;
  const dy = by - ay;
  const lenSq = dx * dx + dy * dy || 1e-6;
  const t = clamp(((px - ax) * dx + (py - ay) * dy) / lenSq, 0, 1);
  const qx = ax + t * dx;
  const qy = ay + t * dy;
  return (px - qx) * (px - qx) + (py - qy) * (py - qy);
}

function sampleElevation(u, v, waterType) {
  // Base gently undulating Anatolian plateau hills peaking toward back ridges.
  const backRidge =
    Math.exp(-((u - 0.34) ** 2 / 0.14 + (v - 0.12) ** 2 / 0.06)) * 0.62 +
    Math.exp(-((u - 0.14) ** 2 / 0.05 + (v - 0.38) ** 2 / 0.07)) * 0.42 +
    Math.exp(-((u - 0.84) ** 2 / 0.06 + (v - 0.24) ** 2 / 0.07)) * 0.44 +
    Math.exp(-((u - 0.16) ** 2 / 0.06 + (v - 0.82) ** 2 / 0.06)) * 0.34 +
    Math.exp(-((u - 0.88) ** 2 / 0.07 + (v - 0.86) ** 2 / 0.06)) * 0.26;
  const microUndulation =
    0.045 * Math.sin(u * 9.5 + v * 4.2) + 0.032 * Math.cos(u * 5.0 - v * 11.2);
  let h = 0.09 + backRidge + microUndulation;

  if (waterType === "river") {
    const spine = 0.48 + 0.16 * Math.sin(u * 5.2 + 0.6);
    const d2 = (v - spine) ** 2;
    const channel = Math.exp(-d2 / 0.011) * 0.42;
    const pocket = Math.exp(-((u - 0.36) ** 2 / 0.015 + (v - 0.30) ** 2 / 0.012)) * 0.28;
    h -= channel + pocket;
  } else if (waterType === "reservoir") {
    const basin = Math.exp(-((u - 0.48) ** 2 / 0.075 + (v - 0.56) ** 2 / 0.065)) * 0.54;
    const arm = Math.exp(-((u - 0.26) ** 2 / 0.02 + (v - 0.50) ** 2 / 0.014)) * 0.34;
    const damWall = u > 0.72 && u < 0.79 && v > 0.34 && v < 0.78 ? 0.16 : 0;
    h = h - basin - arm + damWall;
  } else if (waterType === "wetland") {
    const braidA = Math.exp(-((u - 0.46) ** 2 / 0.09 + (v - 0.52) ** 2 / 0.08)) * 0.28;
    const braidB = Math.exp(-((u - 0.68) ** 2 / 0.03 + (v - 0.66) ** 2 / 0.03)) * 0.24;
    const island = Math.exp(-((u - 0.52) ** 2 / 0.008 + (v - 0.50) ** 2 / 0.008)) * 0.18;
    h = 0.05 + backRidge * 0.65 + microUndulation * 0.7 - braidA - braidB + island;
  } else if (waterType === "sea") {
    const coastFactor = clamp((u * 0.58 + v * 0.58 - 0.28) * 1.45, 0, 1);
    const cove = Math.exp(-((u - 0.55) ** 2 / 0.04 + (v - 0.55) ** 2 / 0.04)) * 0.25;
    h = h * (1 - coastFactor * 0.85) - coastFactor * 0.46 - cove;
  } else if (waterType === "soda_lake") {
    // Terraced alkaline caldera basin with broad travertine shelves and travertine cove
    const calderaBowl = Math.exp(-((u - 0.52) ** 2 / 0.075 + (v - 0.55) ** 2 / 0.068)) * 0.62;
    const bayCutout = Math.exp(-((u - 0.44) ** 2 / 0.02 + (v - 0.92) ** 2 / 0.036)) * 0.38;
    const shelfRing = Math.exp(-((Math.hypot(u - 0.52, v - 0.55) - 0.28) ** 2 / 0.004)) * 0.07;
    h = 0.14 + backRidge * 1.05 + microUndulation * 0.8 - calderaBowl - bayCutout - shelfRing;
  } else {
    // Lake archetype: wide central basin + winding shallow inlet + sunlit front-left bay cutout
    const upperBasin = Math.exp(-((u - 0.56) ** 2 / 0.055 + (v - 0.46) ** 2 / 0.048)) * 0.56;
    const mainBasin = Math.exp(-((u - 0.48) ** 2 / 0.068 + (v - 0.66) ** 2 / 0.065)) * 0.52;
    const inletCurve = 0.22 + 0.14 * Math.sin(v * 7.2);
    const inlet =
      u < 0.55
        ? Math.exp(-((u - inletCurve) ** 2 / 0.011 + (v - 0.40) ** 2 / 0.12)) * 0.24
        : 0;
    const bayCutout = Math.exp(-((u - 0.43) ** 2 / 0.018 + (v - 0.94) ** 2 / 0.035)) * 0.36;
    const eastCove = Math.exp(-((u - 0.72) ** 2 / 0.025 + (v - 0.58) ** 2 / 0.022)) * 0.28;
    const shallowShelf =
      distToSegmentSq(u, v, 0.28, 0.46, 0.62, 0.62) < 0.024 ? 0.06 : 0;
    h = h - upperBasin - mainBasin - inlet - bayCutout - eastCove - shallowShelf;
  }

  return clamp(h, -0.44, 0.78);
}

function clearChildren(node) {
  while (node && node.firstChild) node.removeChild(node.firstChild);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function fnv1aHash(text) {
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return hash >>> 0;
}

function resolveIconId(entity) {
  if (entity.kind === "environment") return "icon-buoy";
  if (entity.kind === "trait") return "icon-trait_pin";
  if (entity.key === "feature:microbialite") return "icon-microbialite";
  if (entity.key === "feature:reed_bed") return "icon-macrophyte";
  if (entity.key === "feature:microbial_mat") return "icon-microbial_mat";
  const sci = (entity.scientific_name || "").toLowerCase();
  if (sci.includes("arctodiaptomus") || sci.includes("daphnia")) return "icon-zooplankton";
  if (sci.includes("alburnus") || sci.includes("salmo") || sci.includes("cyprinus")) {
    return "icon-fish";
  }
  if (sci.includes("odonata") || sci.includes("libellula")) return "icon-insect";
  if (sci.includes("larus") || sci.includes("anas")) return "icon-bird";
  if (entity.zone === "shore_air") return "icon-bird";
  if (entity.zone === "littoral") return "icon-insect";
  if (entity.zone === "benthic") return "icon-zooplankton";
  if (entity.zone === "pelagic") return "icon-fish";
  return "icon-algae";
}

function createOffscreenBuffer(w, h) {
  const buf = document.createElement("canvas");
  buf.width = w;
  buf.height = h;
  return buf;
}

function loadAtlasSprites(onReady) {
  const sprites = new Map();
  return fetch("/assets/habitat/habitat-atlas.svg")
    .then((res) => (res.ok ? res.text() : ""))
    .then((text) => {
      if (!text) return sprites;
      const doc = new DOMParser().parseFromString(text, "image/svg+xml");
      const serializer = new XMLSerializer();
      for (const sym of doc.querySelectorAll("symbol[id]")) {
        const id = sym.getAttribute("id");
        const viewBox = sym.getAttribute("viewBox") || "0 0 128 128";
        const childrenMarkup = Array.from(sym.childNodes)
          .map((node) => serializer.serializeToString(node))
          .join("");
        const svgMarkup = `<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="${viewBox}">${childrenMarkup}</svg>`;
        const img = new Image();
        img.onload = () => onReady(id);
        img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svgMarkup)}`;
        sprites.set(id, img);
      }
      return sprites;
    })
    .catch(() => sprites);
}

function initProdHabitat() {
  const root = document.getElementById("habitat-prod-root");
  const canvas = document.getElementById("hab-canvas");
  const viewport = document.getElementById("hab-viewport");
  const pinsRoot = document.getElementById("hab-pins");
  const unprovenItems = document.getElementById("hab-unproven-items");
  const unprovenStrip = document.getElementById("hab-unproven");
  const stageLayout = document.getElementById("hab-stage-layout");
  const drawer = document.getElementById("hab-entity-drawer");
  const sourcesPanel = document.getElementById("hab-sources-panel");
  if (!root || !canvas || !viewport || !pinsRoot || !drawer) return;

  const bodyId = Number(root.dataset.bodyId);
  const waterType = root.dataset.waterType || "lake";
  let sceneArchetype = waterType;
  const ctx = canvas.getContext("2d");
  const reduceMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");

  const heights = new Float32Array((GRID_N + 1) * (GRID_N + 1));
  const waterCells = [];
  const shoreCells = [];
  const hillCells = [];
  const treeSpots = [];
  const flowRibbons = [];

  function rebuildTerrainGeometry() {
    waterCells.length = 0;
    shoreCells.length = 0;
    hillCells.length = 0;
    treeSpots.length = 0;
    flowRibbons.length = 0;

    for (let j = 0; j <= GRID_N; j += 1) {
      const v = j / GRID_N;
      for (let i = 0; i <= GRID_N; i += 1) {
        const u = i / GRID_N;
        const z = sampleElevation(u, v, sceneArchetype);
        heights[j * (GRID_N + 1) + i] = z;
        if (i > 4 && i < GRID_N - 4 && j > 4 && j < GRID_N - 4) {
          if (z < -0.10) waterCells.push({ u, v, z });
          else if (z >= -0.08 && z <= 0.05) shoreCells.push({ u, v, z });
          else if (z >= 0.14 && z <= 0.64) hillCells.push({ u, v, z });
        }
      }
    }

    // Deterministic clustered conifer groves along hill terraces
    for (let idx = 0; idx < 34 && hillCells.length > 0; idx += 1) {
      const pick = hillCells[fnv1aHash(`tree:${idx}`) % hillCells.length];
      if (pick.u > 0.06 && pick.u < 0.94 && pick.v > 0.06 && pick.v < 0.94) {
        treeSpots.push({
          u: pick.u,
          v: pick.v,
          z: pick.z,
          scale: 0.78 + ((idx * 17) % 10) * 0.045,
        });
      }
    }
    treeSpots.sort((a, b) => a.u + a.v - (b.u + b.v));

    // Build organic animated flow & ripple streamlines confined to water cells
    if (waterCells.length > 0) {
      const candidateSeeds = [0.12, 0.28, 0.44, 0.62, 0.78, 0.91];
      for (const frac of candidateSeeds) {
        const seedCell = waterCells[Math.floor(frac * (waterCells.length - 1))];
        const pts = [];
        let cu = seedCell.u;
        let cv = seedCell.v;
        for (let step = 0; step < 5; step += 1) {
          if (sampleElevation(cu, cv, sceneArchetype) >= -0.02) break;
          pts.push(isoProject(cu, cv, 0.004));
          cu = clamp(cu + 0.028, 0.05, 0.95);
          cv = clamp(
            cv + (sceneArchetype === "river" ? Math.cos(cu * 5.2) * 0.032 : 0.024),
            0.05,
            0.95
          );
        }
        if (pts.length >= 2) flowRibbons.push(pts);
      }
    }
  }

  rebuildTerrainGeometry();

  const terrainCache = createOffscreenBuffer(WORLD_W, WORLD_H);
  const waterOverlayCache = createOffscreenBuffer(WORLD_W, WORLD_H);
  let waterClipPath = null;
  let lastBuiltSeason = null;
  let coniferLoaded = false;

  const state = {
    panX: 0,
    panY: 0,
    zoom: 1.0,
    paused: reduceMotionQuery.matches,
    reducedMotion: reduceMotionQuery.matches,
    layer: "none",
    atlasLayer: "L1",
    atlasLayers: [],
    layerResult: null,
    periodIndex: 0,
    season: "neutral",
    selectedKey: null,
    entities: [],
    positions: new Map(),
    callouts: new Map(),
    isEmpty: true,
    sceneReady: false,
    sceneThreshold: 2,
    overflowCount: 0,
    timeSec: 0,
    isVisible: true,
    isTabActive: !document.hidden,
    rafId: null,
    lastFrameMs: 0,
    lastTriggerBtn: null,
    viewW: 760,
    viewH: 540,
    layerAbort: null,
    evidenceAbort: null,
    evidenceKey: null,
    evidenceAccumulated: null,
  };

  let sprites = new Map();
  const pinButtons = new Map();

  function buildStaticCaches() {
    const theme = SEASON_THEMES[state.season] || SEASON_THEMES.neutral;
    lastBuiltSeason = state.season;

    // --- 1. Build Terrain & Cutaway Slab Backbuffer ---
    const tctx = terrainCache.getContext("2d");
    tctx.clearRect(0, 0, WORLD_W, WORLD_H);

    // Pre-baked soft ambient shadow layers underneath the slab
    const cTop = isoProject(0, 0, 0);
    const cRight = isoProject(1, 0, 0);
    const cFront = isoProject(1, 1, 0);
    const cLeft = isoProject(0, 1, 0);
    for (let s = 4; s >= 1; s -= 1) {
      const spread = s * 8;
      const dropY = WALL_DEPTH + 10 + s * 6;
      tctx.fillStyle = `rgba(22, 43, 46, ${(0.052 - s * 0.008).toFixed(3)})`;
      tctx.beginPath();
      tctx.moveTo(cTop.x, cTop.y + dropY - spread * 0.4);
      tctx.lineTo(cRight.x + spread * 1.4, cRight.y + dropY);
      tctx.lineTo(cFront.x, cFront.y + dropY + spread * 0.85);
      tctx.lineTo(cLeft.x - spread * 1.4, cLeft.y + dropY);
      tctx.closePath();
      tctx.fill();
    }

    const rowStride = GRID_N + 1;
    const step = 1 / GRID_N;

    function getH(gi, gj) {
      return heights[clamp(gj, 0, GRID_N) * rowStride + clamp(gi, 0, GRID_N)];
    }

    // Back-to-front isometric heightfield tiles with Lambertian lighting
    for (let sum = 0; sum <= GRID_N * 2 - 2; sum += 1) {
      const iMin = Math.max(0, sum - (GRID_N - 1));
      const iMax = Math.min(GRID_N - 1, sum);
      for (let i = iMin; i <= iMax; i += 1) {
        const j = sum - i;
        const h00 = getH(i, j);
        const h10 = getH(i + 1, j);
        const h11 = getH(i + 1, j + 1);
        const h01 = getH(i, j + 1);
        const hMid = (h00 + h10 + h11 + h01) * 0.25;

        // World (screen-aligned) gradient for 315-deg illumination
        const dzDu = (h10 + h11 - h00 - h01) * 0.5 / step;
        const dzDv = (h01 + h11 - h00 - h10) * 0.5 / step;
        const dzDx = (dzDu - dzDv) * 0.25;
        const dzDy = (dzDu + dzDv) * 0.5;
        const n = normalizeVec3([-dzDx, -dzDy, 1.0]);
        const ndl = clamp(n[0] * LIGHT_VEC[0] + n[1] * LIGHT_VEC[1] + n[2] * LIGHT_VEC[2], 0, 1);
        const shade = Math.round((0.68 + ndl * 0.46) * 32) / 32;

        let baseColor;
        const isSoda = sceneArchetype === "soda_lake";
        const shorePalette = isSoda ? [216, 213, 199] : theme.shoreRim;
        const shallowPalette = isSoda ? [154, 198, 194] : theme.bedShallow;
        if (hMid < 0) {
          const depthT = clamp(-hMid / 0.42, 0, 1);
          baseColor = mixRgb(shallowPalette, theme.bedDeep, depthT);
        } else if (hMid < 0.045) {
          baseColor = mixRgb(shorePalette, theme.landSun, hMid / 0.045);
        } else if (hMid > theme.snowThreshold) {
          baseColor = mixRgb(theme.ridgeSun, [238, 243, 244], clamp((hMid - theme.snowThreshold) * 4, 0, 0.85));
        } else {
          const ridgeT = clamp((hMid - 0.045) / 0.65, 0, 1);
          const litMix = mixRgb(theme.landSun, theme.ridgeSun, ridgeT);
          baseColor = ndl < 0.46 ? mixRgb(theme.landShade, theme.landMid, ndl / 0.46) : litMix;
        }

        const p0 = isoProject(i * step, j * step, h00);
        const p1 = isoProject((i + 1) * step, j * step, h10);
        const p2 = isoProject((i + 1) * step, (j + 1) * step, h11);
        const p3 = isoProject(i * step, (j + 1) * step, h01);
        const cx = (p0.x + p1.x + p2.x + p3.x) * 0.25;
        const cy = (p0.y + p1.y + p2.y + p3.y) * 0.25;

        tctx.fillStyle = rgbCss(baseColor, shade);
        tctx.beginPath();
        // Slight sub-pixel dilation removes diagonal hairline seams in Chromium
        tctx.moveTo(p0.x + (p0.x - cx) * 0.06, p0.y + (p0.y - cy) * 0.06);
        tctx.lineTo(p1.x + (p1.x - cx) * 0.06, p1.y + (p1.y - cy) * 0.06);
        tctx.lineTo(p2.x + (p2.x - cx) * 0.06, p2.y + (p2.y - cy) * 0.06);
        tctx.lineTo(p3.x + (p3.x - cx) * 0.06, p3.y + (p3.y - cy) * 0.06);
        tctx.closePath();
        tctx.fill();

        // Delicate topographic elevation ring hints on land terraces
        if (hMid > 0.08) {
          for (const lvl of [0.16, 0.30, 0.46, 0.62]) {
            if ((h00 < lvl) !== (h11 < lvl)) {
              tctx.strokeStyle = "rgba(255, 255, 255, 0.14)";
              tctx.lineWidth = 0.85;
              tctx.beginPath();
              tctx.moveTo((p0.x + p1.x) * 0.5, (p0.y + p1.y) * 0.5);
              tctx.lineTo((p2.x + p3.x) * 0.5, (p2.y + p3.y) * 0.5);
              tctx.stroke();
              break;
            }
          }
        }
      }
    }

    // Subtle back-edge terrain crispness
    tctx.strokeStyle = "rgba(43, 63, 46, 0.32)";
    tctx.lineWidth = 1.25;
    tctx.beginPath();
    for (let k = 0; k <= GRID_N; k += 1) {
      const pt = isoProject(k * step, 0, getH(k, 0));
      if (k === 0) tctx.moveTo(pt.x, pt.y);
      else tctx.lineTo(pt.x, pt.y);
    }
    for (let k = 0; k <= GRID_N; k += 1) {
      const pt = isoProject(0, k * step, getH(0, k));
      if (k === 0) tctx.moveTo(pt.x, pt.y);
      else tctx.lineTo(pt.x, pt.y);
    }
    tctx.stroke();

    // --- 2. Cutaway Earth Slab Walls (Sunlit Front-Left + Shaded Front-Right) ---
    function drawCutawayWall(isLeftWall, topGradColor, botGradColor, turfColor) {
      const wallGrad = tctx.createLinearGradient(0, cLeft.y - 20, 0, cFront.y + WALL_DEPTH);
      wallGrad.addColorStop(0, topGradColor);
      wallGrad.addColorStop(0.28, topGradColor);
      wallGrad.addColorStop(1, botGradColor);

      const wall = new Path2D();
      for (let k = 0; k <= GRID_N; k += 1) {
        const u = isLeftWall ? k * step : 1;
        const v = isLeftWall ? 1 : k * step;
        const z = getH(isLeftWall ? k : GRID_N, isLeftWall ? GRID_N : k);
        const pt = isoProject(u, v, z);
        if (k === 0) wall.moveTo(pt.x, pt.y);
        else wall.lineTo(pt.x, pt.y);
      }
      const endCorner = isoProject(1, 1, 0);
      const startCorner = isoProject(isLeftWall ? 0 : 1, isLeftWall ? 1 : 0, 0);
      wall.lineTo(endCorner.x, endCorner.y + WALL_DEPTH);
      wall.lineTo(startCorner.x, startCorner.y + WALL_DEPTH);
      wall.closePath();
      tctx.fillStyle = wallGrad;
      tctx.fill(wall);

      // Concept C shoreline stratigraphy: crisp mineral seams inside the cut face.
      tctx.save();
      tctx.clip(wall);
      const wallTopY = cLeft.y - 20;
      const wallBotY = cFront.y + WALL_DEPTH;
      const strataStep = (wallBotY - wallTopY) / 9;
      for (let s = 0; s < 5; s += 1) {
        tctx.globalAlpha = 0.42;
        tctx.fillStyle = s % 2 === 0 ? theme.strataLit : theme.strataDark;
        tctx.fillRect(0, wallTopY + strataStep * (1.4 + s * 1.25), WORLD_W, strataStep * 0.55);
      }
      tctx.globalAlpha = 0.34;
      tctx.strokeStyle = theme.strataDark;
      tctx.lineWidth = 1.2;
      for (let s = 0; s < 5; s += 1) {
        const sy = wallTopY + strataStep * (1.95 + s * 1.25);
        tctx.beginPath();
        tctx.moveTo(0, sy);
        tctx.lineTo(WORLD_W, sy);
        tctx.stroke();
      }
      tctx.globalAlpha = 1;
      tctx.restore();

      // Stratified organic soil lip under grass along dry cutaway segments
      tctx.fillStyle = turfColor;
      tctx.beginPath();
      for (let k = 0; k <= GRID_N; k += 1) {
        const u = isLeftWall ? k * step : 1;
        const v = isLeftWall ? 1 : k * step;
        const z = getH(isLeftWall ? k : GRID_N, isLeftWall ? GRID_N : k);
        const pt = isoProject(u, v, z);
        if (k === 0) tctx.moveTo(pt.x, pt.y);
        else tctx.lineTo(pt.x, pt.y);
      }
      for (let k = GRID_N; k >= 0; k -= 1) {
        const u = isLeftWall ? k * step : 1;
        const v = isLeftWall ? 1 : k * step;
        const z = getH(isLeftWall ? k : GRID_N, isLeftWall ? GRID_N : k);
        const pt = isoProject(u, v, z);
        tctx.lineTo(pt.x, pt.y + (z >= 0 ? 5.5 : 0));
      }
      tctx.closePath();
      tctx.fill();

      tctx.strokeStyle = "rgba(42, 28, 19, 0.55)";
      tctx.lineWidth = 1.4;
      tctx.beginPath();
      tctx.moveTo(startCorner.x, startCorner.y + WALL_DEPTH);
      tctx.lineTo(endCorner.x, endCorner.y + WALL_DEPTH);
      tctx.stroke();
    }

    drawCutawayWall(true, theme.earthLeftTop, theme.earthLeftBot, theme.turfLipLeft);
    drawCutawayWall(false, theme.earthRightTop, theme.earthRightBot, theme.turfLipRight);

    // Front corner crease & crisp geological base outline
    const cornerTop = isoProject(1, 1, getH(GRID_N, GRID_N));
    const cornerBot = isoProject(1, 1, 0);
    tctx.strokeStyle = "rgba(38, 25, 16, 0.65)";
    tctx.lineWidth = 1.5;
    tctx.beginPath();
    tctx.moveTo(cornerTop.x, cornerTop.y);
    tctx.lineTo(cornerBot.x, cornerBot.y + WALL_DEPTH);
    tctx.stroke();

    // --- 3. Stamp Baked Hillside Conifers onto Terrain Cache ---
    const coniferImg = sprites.get("icon-conifer");
    const hasConifer = coniferImg && coniferImg.complete && coniferImg.naturalWidth > 0;
    for (const spot of treeSpots) {
      const pos = isoProject(spot.u, spot.v, spot.z);
      if (hasConifer) {
        const size = 40 * spot.scale;
        tctx.drawImage(coniferImg, pos.x - size * 0.5, pos.y - size * 0.88, size, size);
      } else {
        tctx.fillStyle = "rgba(72, 102, 54, 0.78)";
        tctx.beginPath();
        tctx.arc(pos.x, pos.y - 6, 7 * spot.scale, 0, Math.PI * 2);
        tctx.fill();
      }
    }

    // --- 4. Build Smooth Marching-Squares Water Overlay Cache & Water Clip Mask ---
    const wctx = waterOverlayCache.getContext("2d");
    wctx.clearRect(0, 0, WORLD_W, WORLD_H);

    const wTopPt = isoProject(0.15, 0.15, 0);
    const wBotPt = isoProject(0.85, 0.85, 0);
    const waterGrad = wctx.createLinearGradient(wTopPt.x, wTopPt.y, wBotPt.x, wBotPt.y);
    waterGrad.addColorStop(0, theme.waterShallow);
    waterGrad.addColorStop(0.48, theme.waterMid);
    waterGrad.addColorStop(1, theme.waterDeep);

    const clip = new Path2D();
    const shoreSegments = [];
    for (let j = 0; j < GRID_N; j += 1) {
      for (let i = 0; i < GRID_N; i += 1) {
        const vals = [getH(i, j), getH(i + 1, j), getH(i + 1, j + 1), getH(i, j + 1)];
        const corners = [
          isoProject(i * step, j * step, 0),
          isoProject((i + 1) * step, j * step, 0),
          isoProject((i + 1) * step, (j + 1) * step, 0),
          isoProject(i * step, (j + 1) * step, 0),
        ];
        if (vals.every((val) => val >= 0)) continue;

        const poly = [];
        const crossings = [];
        for (let k = 0; k < 4; k += 1) {
          const next = (k + 1) % 4;
          const v0 = vals[k];
          const v1 = vals[next];
          const p0 = corners[k];
          const p1 = corners[next];
          if (v0 <= 0) poly.push(p0);
          if ((v0 <= 0) !== (v1 <= 0)) {
            const t = v0 / (v0 - v1);
            const cross = { x: p0.x + (p1.x - p0.x) * t, y: p0.y + (p1.y - p0.y) * t };
            poly.push(cross);
            crossings.push(cross);
          }
        }
        if (poly.length >= 3) {
          const cx = poly.reduce((acc, p) => acc + p.x, 0) / poly.length;
          const cy = poly.reduce((acc, p) => acc + p.y, 0) / poly.length;
          poly.forEach((p, idx) => {
            const px = p.x + (p.x - cx) * 0.03;
            const py = p.y + (p.y - cy) * 0.03;
            if (idx === 0) clip.moveTo(px, py);
            else clip.lineTo(px, py);
          });
          clip.closePath();
        }
        if (crossings.length === 2) {
          shoreSegments.push(crossings);
        }
      }
    }
    waterClipPath = clip;

    wctx.fillStyle = waterGrad;
    wctx.fill(clip);

    // --- Concept C depth bands (surface / epilimnion / metalimnion /
    // hypolimnion / benthic), baked once into the offscreen overlay cache.
    const bandTop = SLAB_TOP_Y;
    const bandBottom = SLAB_TOP_Y + HALF_H * 2;
    const bandY = (frac) => bandTop + (bandBottom - bandTop) * frac;
    wctx.save();
    wctx.clip(clip);
    wctx.fillStyle = "rgba(255, 255, 255, 0.07)";
    wctx.fillRect(0, bandY(0), WORLD_W, bandY(0.16) - bandY(0));
    wctx.fillStyle = "rgba(16, 50, 58, 0.10)";
    wctx.fillRect(0, bandY(0.82), WORLD_W, bandY(1) - bandY(0.82));
    // Crisp stratigraphic seams framing the five lake zones.
    wctx.strokeStyle = "rgba(232, 250, 251, 0.20)";
    wctx.lineWidth = 1.1;
    for (const frac of [0.16, 0.64, 0.82]) {
      wctx.beginPath();
      wctx.moveTo(0, bandY(frac));
      wctx.lineTo(WORLD_W, bandY(frac));
      wctx.stroke();
    }
    // Thermocline seam at the top of the metalimnion.
    wctx.strokeStyle = "rgba(235, 250, 251, 0.34)";
    wctx.lineWidth = 1.6;
    wctx.beginPath();
    wctx.moveTo(0, bandY(0.46));
    wctx.lineTo(WORLD_W, bandY(0.46));
    wctx.stroke();
    // 315-degree light-refraction shafts entering the epilimnion.
    wctx.strokeStyle = "rgba(240, 252, 252, 0.15)";
    wctx.lineWidth = 2.2;
    wctx.lineCap = "round";
    for (const shaftX of [250, 470, 690, 910, 1120]) {
      wctx.beginPath();
      wctx.moveTo(shaftX, bandY(0.02));
      wctx.quadraticCurveTo(shaftX + 16, bandY(0.20), shaftX + 42, bandY(0.34));
      wctx.stroke();
    }
    wctx.restore();

    // Mineral shoreline rim (stratigraphy) then razor-smooth foam meniscus.
    wctx.save();
    wctx.globalAlpha = 0.55;
    wctx.strokeStyle = theme.sedimentTop;
    wctx.lineWidth = 3.4;
    wctx.lineCap = "round";
    wctx.beginPath();
    for (const [a, b] of shoreSegments) {
      wctx.moveTo(a.x, a.y);
      wctx.lineTo(b.x, b.y);
    }
    wctx.stroke();
    wctx.restore();
    wctx.strokeStyle = "rgba(235, 250, 251, 0.75)";
    wctx.lineWidth = 1.6;
    wctx.beginPath();
    for (const [a, b] of shoreSegments) {
      wctx.moveTo(a.x, a.y);
      wctx.lineTo(b.x, b.y);
    }
    wctx.stroke();

    // Translucent glass-like water cutaway face wherever lake/channel touches front edges
    function drawCutawayWaterLens(isLeftWall) {
      wctx.fillStyle = isLeftWall ? "rgba(66, 152, 164, 0.62)" : "rgba(32, 102, 118, 0.70)";
      let active = false;
      for (let k = 0; k < GRID_N; k += 1) {
        const z0 = getH(isLeftWall ? k : GRID_N, isLeftWall ? GRID_N : k);
        const z1 = getH(isLeftWall ? k + 1 : GRID_N, isLeftWall ? GRID_N : k + 1);
        if (z0 >= 0 && z1 >= 0) continue;
        const u0 = isLeftWall ? k * step : 1;
        const v0 = isLeftWall ? 1 : k * step;
        const u1 = isLeftWall ? (k + 1) * step : 1;
        const v1 = isLeftWall ? 1 : (k + 1) * step;
        const t0 = isoProject(u0, v0, 0);
        const t1 = isoProject(u1, v1, 0);
        const b0 = isoProject(u0, v0, Math.min(0, z0));
        const b1 = isoProject(u1, v1, Math.min(0, z1));

        wctx.beginPath();
        wctx.moveTo(t0.x, t0.y);
        wctx.lineTo(t1.x, t1.y);
        wctx.lineTo(b1.x, b1.y);
        wctx.lineTo(b0.x, b0.y);
        wctx.closePath();
        wctx.fill();
        active = true;
      }
      if (active) {
        wctx.strokeStyle = "rgba(220, 248, 250, 0.72)";
        wctx.lineWidth = 1.6;
        wctx.beginPath();
        let penDown = false;
        for (let k = 0; k <= GRID_N; k += 1) {
          const z = getH(isLeftWall ? k : GRID_N, isLeftWall ? GRID_N : k);
          if (z < 0) {
            const pt = isoProject(isLeftWall ? k * step : 1, isLeftWall ? 1 : k * step, 0);
            if (!penDown) {
              wctx.moveTo(pt.x, pt.y);
              penDown = true;
            } else {
              wctx.lineTo(pt.x, pt.y);
            }
          } else {
            penDown = false;
          }
        }
        wctx.stroke();
      }
    }

    drawCutawayWaterLens(true);
    drawCutawayWaterLens(false);
  }

  function placeEntityInDiorama(entity, indexInZone, zoneCount) {
    const h1 = fnv1aHash(entity.key);
    const h2 = fnv1aHash(`${entity.key}:v`);

    let chosen = { u: 0.5, v: 0.5, z: -0.2 };
    if (entity.kind === "environment") {
      if (waterCells.length) {
        const slot = Math.floor(((indexInZone + 0.5) / Math.max(1, zoneCount)) * (waterCells.length - 1));
        chosen = waterCells[clamp(slot, 0, waterCells.length - 1)];
      }
      return { ...isoProject(chosen.u, chosen.v, 0.01), u: chosen.u, v: chosen.v, z: 0.01 };
    }
    if (entity.kind === "trait") {
      if (waterCells.length) {
        chosen = waterCells[Math.floor(waterCells.length * 0.25)];
      }
      return { ...isoProject(chosen.u, chosen.v, 0.08), u: chosen.u, v: chosen.v, z: 0.08 };
    }
    if ((entity.zone === "pelagic" || entity.zone === "benthic" || entity.zone === "surface") && waterCells.length) {
      chosen = waterCells[h1 % waterCells.length];
      const depthZ = entity.zone === "benthic" ? chosen.z * 0.85 : entity.zone === "pelagic" ? chosen.z * 0.42 : 0.01;
      return { ...isoProject(chosen.u, chosen.v, depthZ), u: chosen.u, v: chosen.v, z: depthZ };
    }
    if (entity.zone === "littoral" && shoreCells.length) {
      chosen = shoreCells[h1 % shoreCells.length];
      return { ...isoProject(chosen.u, chosen.v, chosen.z + 0.03), u: chosen.u, v: chosen.v, z: chosen.z + 0.03 };
    }
    if (entity.zone === "shore_air" && hillCells.length) {
      chosen = hillCells[(h1 + h2) % hillCells.length];
      const airZ = chosen.z + 0.26;
      return { ...isoProject(chosen.u, chosen.v, airZ), u: chosen.u, v: chosen.v, z: airZ };
    }
    return { ...isoProject(0.52, 0.54, -0.15), u: 0.52, v: 0.54, z: -0.15 };
  }

  function assignNonOverlappingCallouts(provenKeys) {
    state.callouts.clear();
    // Guaranteed non-overlapping exterior slots framing the isometric diorama
    const perimeterSlots = [
      { x: 220, y: 98 },
      { x: 690, y: 52 },
      { x: 1160, y: 98 },
      { x: 165, y: 245 },
      { x: 1215, y: 245 },
      { x: 165, y: 455 },
      { x: 1215, y: 455 },
      { x: 225, y: 635 },
      { x: 1155, y: 635 },
      { x: 690, y: 722 },
      { x: 430, y: 726 },
      { x: 950, y: 726 },
      { x: 430, y: 56 },
      { x: 950, y: 56 },
    ];
    const used = new Set();

    for (const key of provenKeys) {
      const pos = state.positions.get(key);
      if (!pos) continue;
      let bestIdx = -1;
      let bestDist = Infinity;
      for (let sIdx = 0; sIdx < perimeterSlots.length; sIdx += 1) {
        if (used.has(sIdx)) continue;
        // Prefer the 10 guaranteed non-overlapping primary slots before touching fallback slots
        if (sIdx >= 10 && used.size < 10) continue;
        const slot = perimeterSlots[sIdx];
        const dist = Math.hypot(slot.x - pos.x, slot.y - pos.y);
        if (dist < bestDist) {
          bestDist = dist;
          bestIdx = sIdx;
        }
      }
      if (bestIdx >= 0) {
        used.add(bestIdx);
        state.callouts.set(key, { ...perimeterSlots[bestIdx] });
      } else {
        const sideSign = pos.x >= SLAB_TOP_X ? 1 : -1;
        state.callouts.set(key, {
          x: clamp(pos.x + sideSign * 220, 140, WORLD_W - 140),
          y: clamp(pos.y - 60, 56, WORLD_H - 56),
        });
      }
    }
  }

  function measureViewport() {
    const rect = viewport.getBoundingClientRect();
    state.viewW = Math.max(280, Math.floor(rect.width));
    state.viewH = Math.max(260, Math.floor(rect.height));
  }

  function clampCamera(panX, panY, zoom) {
    const z = clamp(zoom, MIN_ZOOM, MAX_ZOOM);
    const maxPanX = 360 * z;
    const maxPanY = 230 * z;
    return {
      panX: clamp(panX, -maxPanX, maxPanX),
      panY: clamp(panY, -maxPanY, maxPanY),
      zoom: z,
    };
  }

  function worldToScreen(wx, wy, width, height) {
    const baseScale = Math.min(width / (WORLD_W * 0.98), height / (WORLD_H * 0.98));
    const scale = baseScale * state.zoom;
    return {
      x: (wx - WORLD_W / 2 - state.panX) * scale + width / 2,
      y: (wy - WORLD_H / 2 - state.panY) * scale + height / 2,
      scale,
    };
  }

  function applyCameraNow(panX, panY, zoom) {
    const c = clampCamera(panX, panY, zoom);
    state.panX = c.panX;
    state.panY = c.panY;
    state.zoom = c.zoom;
    drawScene();
  }

  function entityMotionOffset(ent, basePos) {
    let ax = basePos.x;
    let ay = basePos.y;
    if (ent.kind === "environment") {
      ay += Math.sin(state.timeSec * 1.6 + ax * 0.01) * 2.8;
    } else if (ent.zone === "pelagic") {
      ax += Math.sin(state.timeSec * 0.65 + ax * 0.012) * 18;
      ay += Math.sin(state.timeSec * 1.15 + ay * 0.02) * 5;
    } else if (ent.zone === "shore_air") {
      ax += Math.sin(state.timeSec * 0.55 + ax * 0.01) * 16;
      ay += Math.cos(state.timeSec * 1.1) * 5;
    }
    return { ax, ay };
  }

  function rebuildDomFromEntities() {
    clearChildren(pinsRoot);
    if (unprovenItems) clearChildren(unprovenItems);
    pinButtons.clear();
    state.positions.clear();

    const envList = state.entities.filter((e) => e.kind === "environment");
    let envIdx = 0;
    let unprovenCount = 0;
    const provenKeys = [];

    for (const ent of state.entities) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = ent.kind === "trait" ? "hab-pin hab-pin-trait" : "hab-pin";
      btn.dataset.entityKey = ent.key;
      btn.setAttribute("aria-expanded", "false");
      btn.appendChild(el("span", "hab-pin-title", ent.name_tr));
      btn.appendChild(
        el("span", "hab-pin-meta", `${ent.badge_label} · ${ent.evidence_count} kanıt`)
      );
      btn.addEventListener("click", () => openEntityDrawer(ent.key, btn));
      pinButtons.set(ent.key, btn);

      if (ent.zone === "unproven" && unprovenItems) {
        unprovenCount += 1;
        unprovenItems.appendChild(btn);
      } else {
        const pos = placeEntityInDiorama(
          ent,
          ent.kind === "environment" ? envIdx++ : 0,
          Math.max(1, envList.length)
        );
        state.positions.set(ent.key, pos);
        provenKeys.push(ent.key);
        pinsRoot.appendChild(btn);
      }
    }

    assignNonOverlappingCallouts(provenKeys);

    if (unprovenStrip) {
      unprovenStrip.hidden = unprovenCount === 0;
    }
    const emptyBanner = document.getElementById("hab-empty-banner");
    if (emptyBanner) {
      emptyBanner.hidden = !state.isEmpty;
    }
    const thresholdBanner = document.getElementById("hab-threshold-banner");
    if (thresholdBanner) {
      const belowThreshold = !state.isEmpty && !state.sceneReady;
      thresholdBanner.hidden = !belowThreshold;
      clearChildren(thresholdBanner);
      if (belowThreshold) {
        thresholdBanner.appendChild(
          el(
            "p",
            "",
            `Bu su varlığında henüz ${state.entities.length} kanıtlı sahne varlığı bulunuyor (tam diorama eşiği: ${state.sceneThreshold}). Mevcut kanıtı açabilir veya kesite geçebilirsiniz.`
          )
        );
        const pLink = document.createElement("p");
        const anchor = el("a", "", "Damıtılmış özet ve ölçümlere geç");
        anchor.href = "#ozet";
        pLink.appendChild(anchor);
        thresholdBanner.appendChild(pLink);
      }
    }

    renderListView();
    drawScene();
  }

  function renderListView() {
    const groupsRoot = document.getElementById("hab-list-groups");
    if (!groupsRoot) return;
    clearChildren(groupsRoot);
    const layerZones = new Set(ATLAS_LAYER_ZONES[state.atlasLayer] || []);
    const zoneEntries = Object.entries(ZONE_LABELS).filter(
      ([zoneKey]) =>
        layerZones.has(zoneKey) || zoneKey === "unproven"
    );
    // Defensive: zones emitted by newer artifacts (e.g. `basin` spellings
    // or future zones) still render under their own label.
    for (const ent of state.entities) {
      const z = ent.zone || "unproven";
      if (!(z in ZONE_LABELS) && !zoneEntries.some(([k]) => k === z)) {
        zoneEntries.push([z, z]);
      }
    }
    for (const [zoneKey, zoneLabel] of zoneEntries) {
      const card = el("article", "hab-list-card");
      card.appendChild(el("h4", "", zoneLabel));
      const ul = document.createElement("ul");
      const matches = state.entities.filter((e) => (e.zone || "unproven") === zoneKey);
      if (!matches.length) {
        ul.appendChild(el("li", "lake-note", "Henüz kanıt yok."));
      } else {
        for (const ent of matches) {
          const li = document.createElement("li");
          const btn = el("button", "hab-list-entity-btn");
          btn.type = "button";
          btn.dataset.entityKey = ent.key;
          btn.appendChild(el("span", "", ent.name_tr));
          btn.appendChild(
            el(
              "small",
              "",
              `${ent.badge_label} · ${ent.evidence_count} kanıt${
                ent.source_label ? ` · ${ent.source_label}` : ""
              }`
            )
          );
          btn.addEventListener("click", () => openEntityDrawer(ent.key, btn));
          li.appendChild(btn);
          ul.appendChild(li);
        }
      }
      card.appendChild(ul);
      groupsRoot.appendChild(card);
    }
    const overflowNote = document.getElementById("hab-overflow-note");
    if (overflowNote) {
      overflowNote.hidden = state.overflowCount <= 0;
      overflowNote.textContent =
        state.overflowCount > 0 ? `+${state.overflowCount} ek varlık sınır dışında` : "";
    }
    const noData = document.getElementById("hab-atlas-nodata");
    if (noData) {
      const layerHasData = (ATLAS_LAYER_ZONES[state.atlasLayer] || []).some((z) =>
        state.entities.some((e) => (e.zone || "unproven") === z)
      );
      noData.hidden = layerHasData;
      noData.textContent = layerHasData
        ? ""
        : "Bu katmanda henüz kanıtlanmış veri yok — boş katman veri yokluğu olarak gösteriliyor.";
    }
  }

  function applyAtlasLayer(layer) {
    if (!ATLAS_LAYER_ZONES[layer]) return;
    state.atlasLayer = layer;
    document.querySelectorAll("[data-atlas-layer]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(btn.dataset.atlasLayer === layer));
    });
    const img = document.getElementById("hab-atlas-plate-img");
    if (img && ATLAS_LAYER_PLATES[layer]) img.src = ATLAS_LAYER_PLATES[layer];
    const note = document.getElementById("hab-atlas-plate-note");
    if (note) note.textContent = ATLAS_LAYER_NOTES[layer] || layer;
    renderListView();
  }

  function drawEntitySprite(ent, ax, ay, isUnderwater) {
    const iconId = resolveIconId(ent);
    const img = sprites.get(iconId);
    const size =
      ent.key === "feature:microbialite" ? 96 : ent.kind === "environment" ? 54 : 74;
    ctx.save();
    if (isUnderwater) ctx.globalAlpha = 0.94;
    if (img && img.complete && img.naturalWidth > 0) {
      ctx.drawImage(img, ax - size * 0.5, ay - size * 0.5, size, size);
    } else {
      ctx.fillStyle = ent.kind === "trait" ? "#9f3d19" : "#eaf3f3";
      ctx.beginPath();
      ctx.arc(ax, ay, 12, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  function drawScene() {
    if (lastBuiltSeason !== state.season) {
      buildStaticCaches();
    }
    const w = state.viewW;
    const h = state.viewH;
    const dpr = Math.min(window.devicePixelRatio || 1, MAX_DPR);
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
    }

    const theme = SEASON_THEMES[state.season] || SEASON_THEMES.neutral;
    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.fillStyle = theme.backdrop;
    ctx.fillRect(0, 0, w, h);

    const baseScale = Math.min(w / (WORLD_W * 0.98), h / (WORLD_H * 0.98));
    const camScale = baseScale * state.zoom;
    const camShiftX = -state.panX * camScale;
    const camShiftY = -state.panY * camScale;

    ctx.save();
    ctx.translate(w / 2 + camShiftX, h / 2 + camShiftY);
    ctx.scale(camScale, camScale);
    ctx.translate(-WORLD_W / 2, -WORLD_H / 2);

    // Layer 1: Cached sculpted terrain slab & hills
    ctx.drawImage(terrainCache, 0, 0);

    const underwater = [];
    const abovewater = [];
    const nodeAnchors = [];
    for (const ent of state.entities) {
      const basePos = state.positions.get(ent.key);
      if (!basePos) continue;
      const { ax, ay } = entityMotionOffset(ent, basePos);
      const item = { ent, ax, ay };
      nodeAnchors.push(item);
      if (ent.zone === "pelagic" || ent.zone === "benthic") underwater.push(item);
      else abovewater.push(item);
    }
    underwater.sort((a, b) => a.ay - b.ay);
    abovewater.sort((a, b) => a.ay - b.ay);

    // Layer 2: Soft underwater bed contact shadows
    ctx.fillStyle = "rgba(18, 49, 56, 0.24)";
    for (const item of underwater) {
      ctx.beginPath();
      ctx.ellipse(item.ax + 2, item.ay + 22, 22, 7, 0, 0, Math.PI * 2);
      ctx.fill();
    }

    // Layer 3: Submerged fauna & benthic features
    for (const item of underwater) {
      drawEntitySprite(item.ent, item.ax, item.ay, true);
    }

    // Layer 4: Translucent water depth overlay + clipped Honest Measurement Layer + flow streamlines
    ctx.drawImage(waterOverlayCache, 0, 0);
    if (waterClipPath) {
      ctx.save();
      ctx.clip(waterClipPath);
      if (state.layer !== "none" && state.layerResult) {
        if (state.layerResult.status === "no_data") {
          ctx.fillStyle = "rgba(128, 138, 142, 0.56)";
          ctx.fillRect(0, 0, WORLD_W, WORLD_H);
        } else {
          const meta = LAYER_META[state.layer] || LAYER_META.ph;
          const [r, g, b] = meta.color;
          ctx.fillStyle = `rgba(${r}, ${g}, ${b}, 0.36)`;
          ctx.fillRect(0, 0, WORLD_W, WORLD_H);
          if (state.layerResult.has_conflict) {
            ctx.strokeStyle = "rgba(255, 240, 230, 0.42)";
            ctx.lineWidth = 3;
            for (let sx = -WORLD_H; sx < WORLD_W + WORLD_H; sx += 24) {
              ctx.beginPath();
              ctx.moveTo(sx, 0);
              ctx.lineTo(sx - 260, WORLD_H);
              ctx.stroke();
            }
          }
        }
      }

      // Animated dashed flow / wave lines clipped inside water basin
      ctx.strokeStyle = "rgba(232, 249, 250, 0.52)";
      ctx.lineWidth = 1.8;
      ctx.setLineDash([12, 12]);
      ctx.lineDashOffset = -(state.timeSec * (waterType === "river" ? 26 : 14));
      for (const pts of flowRibbons) {
        ctx.beginPath();
        pts.forEach((pt, idx) => {
          if (idx === 0) ctx.moveTo(pt.x, pt.y);
          else ctx.lineTo(pt.x, pt.y);
        });
        ctx.stroke();
      }
      ctx.setLineDash([]);
      ctx.restore();
    }

    // Layer 5: Shore, littoral & air entities above water
    for (const item of abovewater) {
      if (item.ent.zone === "shore_air" || item.ent.kind === "trait") {
        ctx.fillStyle = "rgba(18, 49, 56, 0.16)";
        ctx.beginPath();
        ctx.ellipse(item.ax + 3, item.ay + 26, 18, 6, 0, 0, Math.PI * 2);
        ctx.fill();
      }
      drawEntitySprite(item.ent, item.ax, item.ay, false);
    }

    // Layer 6: Glowing circular observation nodes & dashed leader lines to floating callouts
    const pulse = 0.5 + 0.5 * Math.sin(state.timeSec * 2.4);
    for (const item of nodeAnchors) {
      const { ent, ax, ay } = item;
      const callout = state.callouts.get(ent.key);
      const isSelected = state.selectedKey === ent.key;
      const isTrait = ent.kind === "trait";

      if (callout) {
        ctx.save();
        ctx.strokeStyle = isSelected
          ? "#0f4f59"
          : isTrait
            ? "rgba(159, 61, 25, 0.72)"
            : "rgba(22, 110, 122, 0.68)";
        ctx.lineWidth = isSelected ? 1.9 : 1.25;
        ctx.setLineDash(isSelected ? [] : [4, 4]);
        ctx.beginPath();
        ctx.moveTo(ax, ay);
        ctx.lineTo(callout.x, callout.y);
        ctx.stroke();
        ctx.restore();
      }

      // Soft outer glow halo
      ctx.fillStyle = isTrait
        ? `rgba(226, 114, 69, ${(0.24 + pulse * 0.14).toFixed(2)})`
        : `rgba(74, 210, 218, ${(0.28 + pulse * 0.16).toFixed(2)})`;
      ctx.beginPath();
      ctx.arc(ax, ay, 11 + pulse * 3, 0, Math.PI * 2);
      ctx.fill();

      // Inner luminous core + stroke
      ctx.fillStyle = "#ffffff";
      ctx.strokeStyle = isTrait ? "#9f3d19" : "#176f7d";
      ctx.lineWidth = isSelected ? 2.4 : 1.8;
      ctx.beginPath();
      ctx.arc(ax, ay, isSelected ? 5.6 : 4.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    ctx.restore();
    ctx.restore();

    // Sync accessible DOM callout buttons to callout anchors via transform3d
    const compactPad = w < 560 ? 54 : 96;
    for (const [key] of state.positions.entries()) {
      const btn = pinButtons.get(key);
      const callout = state.callouts.get(key);
      if (!btn || !callout) continue;
      const pt = worldToScreen(callout.x, callout.y, w, h);
      const cx = clamp(pt.x, compactPad, Math.max(compactPad, w - compactPad));
      const cy = clamp(pt.y, 22, Math.max(22, h - 22));
      const visible = pt.x >= -60 && pt.x <= w + 60 && pt.y >= -40 && pt.y <= h + 40;
      btn.style.transform = `translate3d(${cx.toFixed(1)}px, ${cy.toFixed(1)}px, 0) translate(-50%, -50%)`;
      btn.style.opacity = visible ? "1" : "0";
      btn.style.pointerEvents = visible ? "auto" : "none";
      btn.hidden = !visible;
    }
  }

  function renderEvidenceRow(row, label) {
    const card = el("div", "hab-evidence-card");
    const heading = row.property_key
      ? `${row.value} ${row.unit_raw || ""} (${row.time_start || "tarihsiz"})`
      : label || MENTION_LABELS[row.mention_type] || row.mention_type || "Kanıt";
    card.appendChild(el("strong", "", heading));
    if (row.title) card.appendChild(el("div", "", row.title));
    if (row.quote_span) card.appendChild(el("blockquote", "", row.quote_span));
    const meta = el("div", "hab-evidence-meta");
    if (row.page_no) meta.appendChild(el("span", "", `Sayfa ${row.page_no}`));
    if (row.extraction_method) meta.appendChild(el("span", "", `Yöntem: ${row.extraction_method}`));
    if (row.evidence_link) {
      const a = el("a", "", `Kanıtı aç (s.${row.page_no})`);
      a.href = row.evidence_link;
      meta.appendChild(a);
    } else if (row.paper_id) {
      const a = el("a", "", `Kanıtı aç (s.${row.page_no || 1})`);
      a.href = `/makaleler/${row.paper_id}`;
      meta.appendChild(a);
    }
    if (row.pdf_link) {
      const pLink = el("a", "", "Yerel PDF");
      pLink.href = row.pdf_link;
      meta.appendChild(pLink);
    }
    if (row.source_label) {
      const badge = el(
        "span",
        row.source_label.includes("GBIF")
          ? "hab-source-badge hab-source-gbif"
          : "hab-source-badge",
        row.source_label
      );
      meta.appendChild(badge);
    }
    card.appendChild(meta);
    // Drawer fallback (#29): local PDF absent (pdf_url null) — show the full
    // DergiPark bibliography instead of a dead PDF link. GBIF rows carry no
    // bibliography and are never presented as DergiPark.
    const bib = row.bibliography;
    if (!row.pdf_url && !row.pdf_link && bib) {
      const cit = el("div", "hab-citation");
      const authors = (bib.authors || []).join(", ");
      const citeLine = [
        authors,
        bib.year ? String(bib.year) : "",
        bib.title || "",
        [bib.journal || "", bib.volume || "", bib.issue ? `(${bib.issue})` : ""]
          .filter(Boolean)
          .join(" "),
      ]
        .filter(Boolean)
        .join(". ");
      if (citeLine) cit.appendChild(el("p", "", citeLine));
      const links = el("p", "");
      if (bib.doi_url) {
        const d = el("a", "", `DOI: ${bib.doi}`);
        d.href = bib.doi_url;
        links.appendChild(d);
      }
      if (bib.dergipark_url) {
        const dd = el("a", "", "DergiPark sayfası");
        dd.href = bib.dergipark_url;
        links.appendChild(dd);
      }
      if (links.childNodes.length) cit.appendChild(links);
      cit.appendChild(
        el(
          "p",
          "hab-citation-note",
          "Yerel PDF bu kurulumda yok; alıntı ve sayfa numarası yukarıda, tam kaynakça burada."
        )
      );
      card.appendChild(cit);
    }
    return card;
  }

  function renderEvidenceGroups(body, conflicts, key, triggerBtn, data) {
    const pres = data.presence_rows || [];
    const others = data.other_mention_rows || [];
    const occs = data.occurrence_rows || [];
    const weak = data.weak_links || [];
    if (pres.length && others.some((r) => r.mention_type === "absence")) {
      conflicts.hidden = false;
      conflicts.textContent =
        "Aynı takson için varlık (presence) ve yokluk (absence) satırları ayrı gösteriliyor";
    } else {
      conflicts.hidden = true;
    }
    if (pres.length) {
      body.appendChild(el("h4", "", `Kanıt / Varlık satırları (${pres.length})`));
      for (const r of pres) body.appendChild(renderEvidenceRow(r, "Varlık (presence)"));
    }
    if (others.length) {
      body.appendChild(el("h4", "", `Diğer anma türleri (${others.length})`));
      for (const r of others) body.appendChild(renderEvidenceRow(r, null));
    }
    if (occs.length) {
      body.appendChild(el("h4", "", `Konum gözlem kayıtları (${occs.length})`));
      for (const o of occs) {
        const card = el("div", "hab-evidence-card");
        card.appendChild(
          el("strong", "", `${o.basis_of_record} · ${o.match_method || ""}`)
        );
        if (o.coordinates_suppressed) {
          card.appendChild(
            el("p", "lake-note", "Tehdit altındaki tür: koordinatlar gizlendi.")
          );
        }
        if (o.source_record_url) {
          const a = el("a", "", "GBIF kaydını aç");
          a.href = o.source_record_url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          card.appendChild(a);
        }
        body.appendChild(card);
      }
    }
    if (weak.length) {
      body.appendChild(el("h4", "", "Zayıf bağlar (same_paper — sahnede çizilmez)"));
      for (const w of weak) body.appendChild(renderEvidenceRow(w, "Zayıf bağ (same_paper)"));
    }
    if (data.other_waters && data.other_waters.length) {
      body.appendChild(el("h4", "", "Başka sularda da anılıyor"));
      const linksWrap = el("p", "lake-note");
      data.other_waters.forEach((oid, idx) => {
        if (idx > 0) linksWrap.appendChild(document.createTextNode(" · "));
        const a = el("a", "", `Su varlığı #${oid}`);
        a.href = `/sular/${oid}`;
        linksWrap.appendChild(a);
      });
      body.appendChild(linksWrap);
      if (data.other_waters_truncated) {
        body.appendChild(
          el("p", "lake-note", "Yalnız ilk 10 su varlığı gösteriliyor; başka sular da var.")
        );
      }
    }
    if (data.truncated && data.next_cursor) {
      const remaining = Number.isFinite(data.remaining_count)
        ? ` (${data.remaining_count} kanıt kaldı)`
        : "";
      const moreBtn = el("button", "hab-btn", `Daha fazla kanıt yükle${remaining}`);
      moreBtn.id = "hab-load-more-ev";
      moreBtn.type = "button";
      moreBtn.addEventListener("click", () =>
        openEntityDrawer(key, triggerBtn, data.next_cursor)
      );
      body.appendChild(moreBtn);
    }
  }

  async function openEntityDrawer(key, triggerBtn, appendCursor = null) {
    const ent = state.entities.find((e) => e.key === key);
    if (!ent) return;
    if (!appendCursor) {
      state.selectedKey = key;
      state.lastTriggerBtn = triggerBtn || null;
      state.evidenceKey = key;
      state.evidenceAccumulated = null;
      for (const [k, btn] of pinButtons.entries()) {
        btn.setAttribute("aria-expanded", k === key ? "true" : "false");
      }
      document.getElementById("hab-drawer-eyebrow").textContent =
        `${ZONE_LABELS[ent.zone] || ent.zone} · ${ent.badge_label}`;
      document.getElementById("hab-drawer-title").textContent = ent.name_tr;
      document.getElementById("hab-drawer-sci").textContent = ent.scientific_name || "";
      const stamps = document.getElementById("hab-drawer-stamps");
      clearChildren(stamps);
      if (ent.sparse) stamps.appendChild(el("span", "hab-badge hab-badge-warn", "Seyrek veri"));
      drawer.hidden = false;
      if (sourcesPanel) sourcesPanel.hidden = true;
      if (stageLayout) stageLayout.classList.add("drawer-open");
      measureViewport();
      drawScene();
      document.getElementById("hab-drawer-close")?.focus();
    }

    if (state.evidenceAbort) state.evidenceAbort.abort();
    state.evidenceAbort = new AbortController();

    const body = document.getElementById("hab-drawer-body");
    const conflicts = document.getElementById("hab-drawer-conflicts");
    const license = document.getElementById("hab-drawer-license");
    if (!appendCursor) {
      clearChildren(body);
      body.appendChild(el("p", "lake-note", "Kanıtlar yükleniyor…"));
      conflicts.hidden = true;
    }

    const cursorParam = key.startsWith("env:") ? "after_id" : "after";
    const qs = appendCursor
      ? `?${cursorParam}=${encodeURIComponent(appendCursor)}`
      : "";
    try {
      const res = await fetch(
        `/api/v1/water-bodies/${bodyId}/habitat/entities/${encodeURIComponent(key)}/evidence${qs}`,
        { signal: state.evidenceAbort.signal }
      );
      if (!res.ok) {
        clearChildren(body);
        body.appendChild(el("p", "lake-note", "Kanıt verisi alınamadı."));
        return;
      }
      const data = await res.json();
      if (!appendCursor) clearChildren(body);
      else {
        const oldMore = document.getElementById("hab-load-more-ev");
        if (oldMore) oldMore.remove();
      }

      if (data.kind === "environment") {
        if (data.conflict_count > 0) {
          conflicts.hidden = false;
          conflicts.textContent = `${data.source_count} kaynak · ${data.conflict_count} farklı değer (çelişki — ortalanmaz)`;
        }
        for (const item of data.items || []) {
          body.appendChild(renderEvidenceRow(item, null));
        }
        if (data.truncated && data.next_cursor) {
          const moreBtn = el("button", "hab-btn", "Daha fazla kanıt yükle");
          moreBtn.id = "hab-load-more-ev";
          moreBtn.type = "button";
          moreBtn.addEventListener("click", () =>
            openEntityDrawer(key, triggerBtn, data.next_cursor)
          );
          body.appendChild(moreBtn);
        }
      } else {
        if (!appendCursor || state.evidenceKey !== key || !state.evidenceAccumulated) {
          state.evidenceKey = key;
          state.evidenceAccumulated = {
            presence_rows: [],
            other_mention_rows: [],
            weak_links: [],
            occurrence_rows: [],
            other_waters: [],
            other_waters_truncated: false,
          };
        }
        const acc = state.evidenceAccumulated;
        for (const field of [
          "presence_rows",
          "other_mention_rows",
          "weak_links",
          "occurrence_rows",
        ]) {
          acc[field] = acc[field].concat(data[field] || []);
        }
        acc.other_waters = data.other_waters || [];
        acc.other_waters_truncated = Boolean(data.other_waters_truncated);
        acc.truncated = Boolean(data.truncated);
        acc.next_cursor = data.next_cursor;
        acc.remaining_count = data.remaining_count;
        clearChildren(body);
        renderEvidenceGroups(body, conflicts, key, triggerBtn, acc);
      }
      license.textContent = `Lisans: ${data.license_id || "—"} · ${data.attribution || ""}`;
    } catch (err) {
      if (err && err.name === "AbortError") return;
      clearChildren(body);
      body.appendChild(el("p", "lake-note", "Kanıt yüklenirken hata oluştu."));
    }
  }

  function closeDrawer() {
    drawer.hidden = true;
    if (sourcesPanel) sourcesPanel.hidden = false;
    if (stageLayout) stageLayout.classList.remove("drawer-open");
    measureViewport();
    drawScene();
    for (const btn of pinButtons.values()) {
      btn.setAttribute("aria-expanded", "false");
    }
    if (state.lastTriggerBtn) state.lastTriggerBtn.focus();
    state.selectedKey = null;
  }

  async function refreshHonestLayer() {
    const statusBar = document.getElementById("hab-layer-status");
    if (!statusBar) return;
    if (state.layer === "none") {
      state.layerResult = null;
      statusBar.hidden = true;
      clearChildren(statusBar);
      drawScene();
      return;
    }
    if (state.layerAbort) state.layerAbort.abort();
    state.layerAbort = new AbortController();

    const params = new URLSearchParams({ property: state.layer });
    if (state.periodIndex > 0) {
      params.set("period", String(PERIODS[state.periodIndex - 1].start));
    }
    if (state.season !== "neutral") {
      params.set("season", state.season);
    }

    try {
      const res = await fetch(
        `/api/v1/water-bodies/${bodyId}/habitat/layer?${params.toString()}`,
        { signal: state.layerAbort.signal }
      );
      if (!res.ok) return;
      const data = await res.json();
      state.layerResult = data;

      statusBar.hidden = false;
      clearChildren(statusBar);
      statusBar.appendChild(el("span", "hab-badge hab-badge-spatial", data.not_spatial_note));

      const meta = LAYER_META[state.layer];
      if (data.status === "no_data") {
        const periodTxt = state.periodIndex > 0 ? ` (${PERIODS[state.periodIndex - 1].label})` : "";
        statusBar.appendChild(el("strong", "", `${meta.title}${periodTxt}: Bu dönemde ölçüm yok.`));
      } else {
        const unitTxt = data.unit_si ? ` ${data.unit_si}` : "";
        const rangeTxt =
          data.min_value_si === data.max_value_si
            ? `${data.min_value_si}${unitTxt}`
            : `${data.min_value_si}–${data.max_value_si}${unitTxt}`;
        const conflictTxt = data.has_conflict
          ? `${data.source_count} kaynak · ${data.conflict_count} çelişkili değer (çizgili tarama)`
          : `${data.source_count} kaynak · uyumlu`;
        statusBar.appendChild(el("strong", "", `${meta.title}: ${rangeTxt} · ${conflictTxt}`));
        if (Array.isArray(data.mixed_units) && data.mixed_units.length) {
          const excluded = Number(data.excluded_observation_count) || 0;
          statusBar.appendChild(
            el(
              "span",
              "hab-badge hab-badge-warn",
              `Karışık birim dışlandı: ${excluded} ölçüm (${data.mixed_units.join(", ")})`
            )
          );
        }
      }
      if (data.sparse) {
        statusBar.appendChild(el("span", "hab-badge hab-badge-warn", "Seyrek veri"));
      }
      if (state.season !== "neutral" && data.unknown_season_count > 0) {
        statusBar.appendChild(
          el("span", "lake-note", `Mevsimi bilinmiyor: ${data.unknown_season_count} ölçüm`)
        );
      }
      drawScene();
    } catch (err) {
      if (err && err.name === "AbortError") return;
    }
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
    drawScene();
    if (canRunLoop()) {
      state.rafId = requestAnimationFrame(tick);
    } else {
      state.rafId = null;
    }
  }

  // Bind progressive-disclosure controls in Veri Katmanlari & Header
  for (const [btnId, panelId] of [
    ["hab-btn-layer", "hab-panel-layer"],
    ["hab-btn-period", "hab-panel-period"],
    ["hab-btn-season", "hab-panel-season"],
    ["hab-btn-list", "hab-list-view"],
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

  for (const btn of root.querySelectorAll("[data-layer]")) {
    btn.addEventListener("click", () => {
      state.layer = btn.dataset.layer || "none";
      for (const peer of root.querySelectorAll("[data-layer]")) {
        peer.setAttribute("aria-pressed", peer === btn ? "true" : "false");
      }
      refreshHonestLayer();
    });
  }

  for (const btn of root.querySelectorAll("[data-season]")) {
    btn.addEventListener("click", () => {
      state.season = btn.dataset.season || "neutral";
      for (const peer of root.querySelectorAll("[data-season]")) {
        peer.setAttribute("aria-pressed", peer === btn ? "true" : "false");
      }
      buildStaticCaches();
      if (state.layer !== "none") refreshHonestLayer();
      else drawScene();
    });
  }

  const slider = document.getElementById("hab-period-slider");
  const readout = document.getElementById("hab-period-readout");
  if (slider && readout) {
    slider.addEventListener("input", () => {
      state.periodIndex = Number(slider.value) || 0;
      readout.textContent =
        state.periodIndex === 0 ? "Tüm yıllar" : PERIODS[state.periodIndex - 1].label;
      if (state.layer !== "none") refreshHonestLayer();
      else drawScene();
    });
  }

  const pauseBtn = document.getElementById("hab-btn-pause");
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

  document.getElementById("hab-btn-center")?.addEventListener("click", () => {
    applyCameraNow(0, 0, 1.0);
  });
  document.getElementById("hab-btn-zoom-in")?.addEventListener("click", () => {
    applyCameraNow(state.panX, state.panY, state.zoom + 0.35);
  });
  document.getElementById("hab-btn-zoom-out")?.addEventListener("click", () => {
    applyCameraNow(state.panX, state.panY, state.zoom - 0.35);
  });

  for (const btn of root.querySelectorAll("[data-stop]")) {
    btn.addEventListener("click", () => {
      const stop = CAMERA_STOPS[btn.dataset.stop];
      if (stop) applyCameraNow(stop.panX, stop.panY, stop.zoom);
    });
  }

  for (const btn of root.querySelectorAll("[data-atlas-layer]")) {
    btn.addEventListener("click", () => applyAtlasLayer(btn.dataset.atlasLayer));
  }

  document.getElementById("hab-drawer-close")?.addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && !drawer.hidden) closeDrawer();
  });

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
    else return;
    ev.preventDefault();
  });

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
  if ("ResizeObserver" in window) {
    new ResizeObserver(() => {
      measureViewport();
      drawScene();
    }).observe(viewport);
  }
  reduceMotionQuery.addEventListener("change", (ev) => {
    state.reducedMotion = ev.matches;
    if (ev.matches) state.paused = true;
    syncLoop();
    drawScene();
  });
  window.addEventListener("resize", () => {
    measureViewport();
    drawScene();
  });

  window.__HYDROINDEX_PROD_HABITAT__ = {
    isRunning: () => state.rafId !== null,
    getState: () => ({
      bodyId,
      renderer: "isometric-diorama-v2",
      sceneArchetype,
      sceneReady: state.sceneReady,
      layer: state.layer,
      season: state.season,
      periodIndex: state.periodIndex,
      periodYears: PERIOD_YEARS,
      paused: state.paused,
      reducedMotion: state.reducedMotion,
      entityCount: state.entities.length,
      isEmpty: state.isEmpty,
      panX: state.panX,
      panY: state.panY,
      zoom: state.zoom,
    }),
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

  buildStaticCaches();
  measureViewport();
  loadAtlasSprites((loadedId) => {
    if (loadedId === "icon-conifer" && !coniferLoaded) {
      coniferLoaded = true;
      buildStaticCaches();
    }
    drawScene();
  }).then((loaded) => {
    sprites = loaded;
    buildStaticCaches();
    drawScene();
  });
  fetch(`/api/v1/water-bodies/${bodyId}/habitat`)
    .then((res) => (res.ok ? res.json() : null))
    .then((payload) => {
      if (!payload) return;
      if (payload.scene_archetype && payload.scene_archetype !== sceneArchetype) {
        sceneArchetype = payload.scene_archetype;
        rebuildTerrainGeometry();
        buildStaticCaches();
      }
      state.entities = payload.entities || [];
      state.atlasLayers = payload.layers || [];
      state.isEmpty = Boolean(payload.is_empty);
      state.sceneReady = Boolean(payload.scene_ready);
      state.sceneThreshold = Number(payload.scene_threshold || 2);
      state.overflowCount = Number(payload.overflow_count || 0);
      rebuildDomFromEntities();
      syncLoop();
    })
    .catch(() => {});
}

initProdHabitat();
