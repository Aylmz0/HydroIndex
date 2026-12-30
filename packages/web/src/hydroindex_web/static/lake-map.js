// Lake detail map: representative centre, source geometry and nearby water bodies.
const lakeMapElement = document.getElementById("lake-map");
const lakeCenter = JSON.parse(lakeMapElement.dataset.center);
const lakeBodyId = Number(lakeMapElement.dataset.bodyId);
const map = L.map("lake-map", {
  keyboard: true,
  preferCanvas: true,
  wheelDebounceTime: 40,
  zoomAnimation: false,
  fadeAnimation: false,
  attributionControl: true,
}).setView(lakeCenter, 10);
requestAnimationFrame(() => map.invalidateSize({ debounceMoveend: true }));
L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}", {
  attribution: "Tiles &copy; Esri &mdash; Esri, USGS, NOAA",
  maxZoom: 19,
}).addTo(map);

const centroid = L.circleMarker(lakeCenter, {
  renderer: L.canvas(),
  radius: 7,
  color: "#082f3a",
  weight: 2,
}).addTo(map);
centroid.bindTooltip("Temsilî merkez noktası — ölçüm yeri değil");

const bbox = [
  lakeCenter[1] - 1,
  lakeCenter[0] - 1,
  lakeCenter[1] + 1,
  lakeCenter[0] + 1,
].join(",");

fetch("/api/v1/geometries?bbox=" + encodeURIComponent(bbox))
  .then((response) => (response.ok ? response.json() : null))
  .then((data) => {
    if (!data || !data.features.length) {
      document.getElementById("map-status").textContent =
        "Gerçek geometri yok; yalnızca temsilî merkez noktası ve çevre haritası gösteriliyor.";
      return;
    }
    const layer = L.geoJSON(data, {
      style: { color: "#166e7a", weight: 2, fillOpacity: 0.14 },
      onEachFeature: (feature, geoLayer) => {
        const properties = feature.properties;
        const text = document.createElement("span");
        text.textContent =
          `${properties.water_body_id} · ${properties.license_id} · ${properties.match_method}`;
        geoLayer.bindTooltip(text);
      },
    }).addTo(map);
    map.fitBounds(layer.getBounds());
    document.getElementById("map-status").textContent =
      data.features.length + " kaynaklı geometri katmanı gösteriliyor.";
  })
  .catch(() => {
    document.getElementById("map-status").textContent = "Geometri katmanı yüklenemedi.";
  });

fetch("/api/v1/water-bodies?bbox=" + encodeURIComponent(bbox) + "&limit=50")
  .then((response) => (response.ok ? response.json() : null))
  .then((data) => {
    if (!data) return;
    for (const waterBody of data.items) {
      if (waterBody.id === lakeBodyId || !waterBody.lat || !waterBody.lon) continue;
      const marker = L.circleMarker([waterBody.lat, waterBody.lon], {
        renderer: L.canvas(),
        radius: 4,
        color: "#52676e",
        weight: 1,
        fillOpacity: 0.5,
      }).addTo(map);
      const label = document.createElement("span");
      label.textContent = `${waterBody.name_tr} (${waterBody.type})`;
      marker.bindTooltip(label);
      marker.on("click", () => {
        const link = document.createElement("a");
        link.href = `/sular/${waterBody.id}`;
        link.textContent = waterBody.name_tr;
        L.popup().setLatLng([waterBody.lat, waterBody.lon]).setContent(link).openOn(map);
      });
    }
  })
  .catch(() => {});
