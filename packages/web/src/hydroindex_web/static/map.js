// Atlas page map: canvas markers and geometry overlay, all same-origin data.
const map = L.map("map").setView([39.0, 35.0], 6);
const renderer = L.canvas();
L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}", {
  attribution: "Tiles &copy; Esri &mdash; Esri, USGS, NOAA",
}).addTo(map);

let afterId = 0;
let loaded = 0;

async function loadPage() {
  const response = await fetch(`/api/v1/water-bodies?limit=1000&after_id=${afterId}`);
  if (!response.ok) throw new Error("Harita verisi alınamadı");
  const payload = await response.json();
  for (const waterBody of payload.items) {
    const marker = L.circleMarker([waterBody.lat, waterBody.lon], {
      renderer,
      radius: 5,
    });
    const label = document.createElement("span");
    label.textContent = waterBody.name_tr;
    marker.bindTooltip(label);
    marker.on("click", () => {
      const link = document.createElement("a");
      link.href = `/sular/${waterBody.id}`;
      link.textContent = `${waterBody.name_tr} (${waterBody.type}) — ${waterBody.observation_count} ölçüm`;
      L.popup().setLatLng([waterBody.lat, waterBody.lon]).setContent(link).openOn(map);
    });
    marker.addTo(map);
  }
  loaded += payload.returned_count;
  document.getElementById("map-status").textContent =
    `${loaded} varlık gösteriliyor; toplam ${payload.total_count}`;
  if (payload.truncated) {
    afterId = payload.next_cursor;
    await loadPage();
  }
}

loadPage().catch(() => {
  document.getElementById("map-status").textContent = "Harita yüklenemedi.";
});

async function loadGeometries() {
  const response = await fetch("/api/v1/geometries");
  if (!response.ok) return;
  const payload = await response.json();
  if (!payload.features.length) return;
  L.geoJSON(payload, {
    style: { color: "#146b78", weight: 2, fillOpacity: 0.08 },
    onEachFeature: (feature, layer) => {
      const text = document.createElement("span");
      text.textContent = `${feature.properties.water_body_id} — ${feature.properties.license_id}`;
      layer.bindTooltip(text);
    },
  }).addTo(map);
}

loadGeometries().catch(() => {
  document.getElementById("map-status").textContent += " Geometri katmanı yüklenemedi.";
});
