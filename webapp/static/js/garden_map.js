/* Garden map page: Leaflet + OpenStreetMap / satellite tiles, drawing
 * with Leaflet-Geoman. Data comes from window.NEVET_MAP (see app.py
 * map_page) and is saved through the /api/map/* JSON endpoints.
 *
 * Kinds of map items: area (beds, zones), path (walkways, irrigation),
 * point (tap, compost, tree...), asset (a plant / worm bin pin).
 *
 * The same page maps an event (/events/<id>/map, D.event set): the event's
 * own areas, lines and points with event types (stage, food, parking, first
 * aid...), drawn over the garden map, which is shown faded (D.background).
 *
 * Points and areas can also be places (places.py, /api/places/*): venues
 * that host events, and points of sale and service with a status, crew,
 * items and stock, a register (POS mode, /pos/<id>) and supplies that move
 * between them, drawn as arrows (D.urls.board).
 */
(function () {
  'use strict';
  var D = window.NEVET_MAP;
  if (!D || typeof L === 'undefined') return;
  var CSRF = (document.querySelector('meta[name="csrf-token"]') || {}).content || '';
  var CATS = D.categories, PALETTE = D.palette, EV = D.event || null;

  function $(id) { return document.getElementById(id); }
  var shell = $('map-shell'), mapEl = $('garden-map'), sheet = $('map-sheet'), sheetBody = $('sheet-body');

  // ---------------------------------------------------------------- helpers
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function api(method, url, body) {
    return fetch(url, {
      method: method, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
      body: body ? JSON.stringify(body) : undefined
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error(j.error || ('Something went wrong (' + r.status + ').'));
        return j;
      });
    }, function () { throw new Error("Can't reach Nevet right now. Check the connection and try again."); });
  }
  function store(key, val) {
    try { if (val === undefined) return localStorage.getItem(key); localStorage.setItem(key, val); } catch (e) { return null; }
  }

  var ICONS = {
    drop: '<path d="M12 3c3.6 4.3 6 7.6 6 10.6a6 6 0 0 1-12 0C6 10.6 8.4 7.3 12 3z"/>',
    recycle: '<path d="M3.5 19.5h17M5.5 19.5c.8-4.6 3.4-7.5 6.5-7.5s5.7 2.9 6.5 7.5M12 12V8.5M12 10c0-2.2-1.6-3.6-4-3.6 0 2.2 1.6 3.6 4 3.6zM12 9c0-1.9 1.4-3.1 3.5-3.1 0 1.9-1.4 3.1-3.5 3.1z"/>',
    tree: '<path d="M12 21.5v-6M9 21.5h6M12 15.5c-3.9 0-6.5-2.4-6.5-5.6a4.6 4.6 0 0 1 2.9-4.3A4.2 4.2 0 0 1 12 2.5a4.2 4.2 0 0 1 3.6 3.1 4.6 4.6 0 0 1 2.9 4.3c0 3.2-2.6 5.6-6.5 5.6z"/>',
    tools: '<path d="M3 11l9-7 9 7M5.5 9.5V20h13V9.5M9.5 20v-6h5v6"/>',
    bench: '<path d="M4 10.5h16M4.5 14.5h15M6.5 14.5v5M17.5 14.5v5M6.5 10.5V6.5M17.5 10.5V6.5M6.5 6.5h11"/>',
    hive: '<path d="M7 5h10l2.5 3.5L17 12H7L4.5 8.5zM7 12h10l2.5 3.5L17 19H7l-2.5-3.5z"/><circle cx="12" cy="15.5" r="1.1" class="fill"/>',
    barrel: '<path d="M7 3.5h10M7 20.5h10M7.5 3.5c-1.6 3-1.6 14 0 17M16.5 3.5c1.6 3 1.6 14 0 17M6.3 9h11.4M6.3 15h11.4"/>',
    gate: '<path d="M4 21V4M20 21V4M4 7.5h16M4 18h16M8.5 7.5V18M12 7.5V18M15.5 7.5V18"/>',
    antenna: '<path d="M12 13v8M8.5 21h7M9 9.6a4.2 4.2 0 0 1 6 0M6.4 7a8 8 0 0 1 11.2 0"/><circle cx="12" cy="11.6" r="1.4" class="fill"/>',
    pin: '<path d="M12 21s-6.5-5.6-6.5-10.5a6.5 6.5 0 0 1 13 0C18.5 15.4 12 21 12 21z"/><circle cx="12" cy="10.5" r="2.2"/>',
    sprout: '<path d="M12 21v-9M12 12c0-4-3-6.5-7-6.5 0 4 3 6.5 7 6.5zM12 10c0-3 2.2-5 6-5 0 3-2.2 5-6 5zM7 21h10"/>',
    worm: '<path d="M3 15c2-4.5 4-4.5 6 0s4 4.5 6 0 3.5-4 5.5-1.5"/><circle cx="20.5" cy="12.5" r=".8" class="fill"/>',
    area: '<path d="M5 7.5l7-4 7 5-2 11H7z"/><circle cx="5" cy="7.5" r="1.4" class="fill"/><circle cx="12" cy="3.5" r="1.4" class="fill"/><circle cx="19" cy="8.5" r="1.4" class="fill"/><circle cx="17" cy="19.5" r="1.4" class="fill"/><circle cx="7" cy="19.5" r="1.4" class="fill"/>',
    path: '<path d="M4 19c4-1 3.2-7.4 8-8.5S17 6.4 20 5"/><circle cx="4" cy="19" r="1.4" class="fill"/><circle cx="12" cy="10.5" r="1.4" class="fill"/><circle cx="20" cy="5" r="1.4" class="fill"/>',
    trash: '<path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10 11v5.5M14 11v5.5"/>',
    shape: '<path d="M4 18l5-12 6 4 5-3"/><rect x="2.5" y="16.5" width="3" height="3" rx=".6"/><rect x="7.5" y="4.5" width="3" height="3" rx=".6"/><rect x="13.5" y="8.5" width="3" height="3" rx=".6"/><rect x="18.5" y="5.5" width="3" height="3" rx=".6"/>',
    move: '<path d="M12 3v18M3 12h18M12 3l-2.5 2.5M12 3l2.5 2.5M12 21l-2.5-2.5M12 21l2.5-2.5M3 12l2.5-2.5M3 12l2.5 2.5M21 12l-2.5-2.5M21 12l-2.5 2.5"/>',
    open: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5"/><circle cx="12" cy="7.8" r="1" class="fill"/>',
    music: '<path d="M9 17.5V6l10-2v11.5"/><circle cx="6.5" cy="17.5" r="2.5"/><circle cx="16.5" cy="15.5" r="2.5"/>',
    speaker: '<rect x="6" y="3" width="12" height="18" rx="2"/><circle cx="12" cy="14.5" r="3.2"/><circle cx="12" cy="7.3" r="1.2" class="fill"/>',
    food: '<path d="M7 3v8M5 3v5a2 2 0 0 0 4 0V3M7 11v10M16 3c-2 1.5-2.5 4-2.5 7h3v11M16.5 3v18"/>',
    cup: '<path d="M6 4h12l-1.5 15a2 2 0 0 1-2 1.8h-5a2 2 0 0 1-2-1.8zM6.6 9h10.8"/>',
    wc: '<circle cx="7.5" cy="5" r="1.6"/><circle cx="16.5" cy="5" r="1.6"/><path d="M5.5 9h4l.5 6h-1.2l-.3 6h-2l-.3-6H5zM16.5 8.5l2.8 7.5h-1.8V21h-2v-5h-1.8z"/>',
    aid: '<rect x="3.5" y="5.5" width="17" height="14" rx="2.5"/><path d="M12 9v7M8.5 12.5h7M9 5.5V4h6v1.5"/>',
    fire: '<path d="M12 21c-3.6 0-6-2.4-6-5.6 0-3.3 2.6-4.9 3.5-8.4 1.6 1.3 2.2 2.8 2.2 4.4 1-.8 1.6-2 1.7-3.4 2.5 2 4.6 4.6 4.6 7.4 0 3.2-2.4 5.6-6 5.6z"/>',
    tent: '<path d="M2.5 20L12 4l9.5 16zM12 4v16M9 20l3-5 3 5"/>',
    bolt: '<path d="M13 2.5L5 13.5h6l-1 8 8-11h-6z"/>',
    camera: '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>',
    star: '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/>',
    venue: '<path d="M3 20.5h18M4.5 20.5V11L12 4l7.5 7v9.5M9.5 20.5v-5h5v5M4.5 11h15"/>',
    shop: '<path d="M4 9.5V20h16V9.5M3 9.5l2-5.5h14l2 5.5M3 9.5c0 1.4 1.3 2.5 3 2.5s3-1.1 3-2.5c0 1.4 1.3 2.5 3 2.5s3-1.1 3-2.5c0 1.4 1.3 2.5 3 2.5s3-1.1 3-2.5M10 20v-4.5h4V20"/>',
    box: '<path d="M3.5 8L12 3.5 20.5 8v8.5L12 21l-8.5-4.5zM3.5 8L12 12.5 20.5 8M12 12.5V21M7.7 5.8l8.5 4.5"/>',
    coin: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="5"/><path d="M12 9.5v5"/>',
    radio: '<rect x="4" y="9" width="16" height="11.5" rx="2"/><path d="M8 9l9-5.5M8 13.5h4M8 16.5h4"/><circle cx="16" cy="15" r="2"/>',
    till: '<rect x="3.5" y="10" width="17" height="10.5" rx="1.5"/><path d="M6 10V4.5h8V10M7 14h2M11 14h2M15 14h2M7 17h2M11 17h2M15 17h2M16 4.5h3V7"/>',
    arrow: '<path d="M4 12h15M13 6l6 6-6 6"/>'
  };
  function svg(name) { return '<svg class="mi" viewBox="0 0 24 24" aria-hidden="true">' + (ICONS[name] || ICONS.pin) + '</svg>'; }

  function catOf(kind, id) {
    var list = CATS[kind] || [];
    for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i];
    return null;
  }
  function kindIcon(kind, cat) {
    if (kind === 'area') return 'area';
    if (kind === 'path') return 'path';
    var c = catOf(kind, cat);
    return (c && c.icon) || 'pin';
  }

  // measurements (match garden_map.py)
  function rad(d) { return d * Math.PI / 180; }
  function areaM2(lls) {
    var n = lls.length, t = 0, R = 6378137;
    if (n < 3) return 0;
    for (var i = 0; i < n; i++) {
      var a = lls[i], b = lls[(i + 1) % n];
      t += rad(b.lng - a.lng) * (2 + Math.sin(rad(a.lat)) + Math.sin(rad(b.lat)));
    }
    return Math.abs(t * R * R / 2);
  }
  function lengthM(lls) {
    var d = 0;
    for (var i = 1; i < lls.length; i++) d += lls[i - 1].distanceTo(lls[i]);
    return d;
  }
  function fmtArea(m2) {
    if (m2 < 100) return m2.toFixed(1) + ' m²';
    var s = Math.round(m2).toLocaleString() + ' m²';
    if (m2 >= 1000) s += ' · ' + (m2 / 1000).toFixed(m2 >= 10000 ? 0 : 1) + ' dunam';
    return s;
  }
  function fmtLen(m) {
    if (m >= 1000) return (m / 1000).toFixed(2) + ' km';
    return (m < 10 ? m.toFixed(1) : Math.round(m)) + ' m';
  }
  function flatLatLngs(layer) {
    var ll = layer.getLatLngs();
    while (ll.length && Array.isArray(ll[0])) ll = ll[0];
    return ll;
  }
  function measureLayer(kind, layer) {
    if (kind === 'area') return fmtArea(areaM2(flatLatLngs(layer)));
    if (kind === 'path') return fmtLen(lengthM(flatLatLngs(layer)));
    return '';
  }
  function fmtDate(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    return isNaN(d) ? iso.slice(0, 10) : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
  }

  // ---------------------------------------------------------------- map
  var map = L.map(mapEl, { zoomControl: false, maxZoom: 22, worldCopyJump: true, boxZoom: false });
  L.control.zoom({ position: 'bottomright' }).addTo(map);
  L.control.scale({ imperial: false, position: 'bottomleft', maxWidth: 110 }).addTo(map);

  var BASES = {
    street: L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 22, maxNativeZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors'
    }),
    satellite: L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
      maxZoom: 22, maxNativeZoom: 19,
      attribution: 'Imagery &copy; Esri, Maxar, Earthstar Geographics'
    })
  };
  var baseName = store('nevet-map-base') === 'satellite' ? 'satellite' : 'street';
  function setBase(name) {
    Object.keys(BASES).forEach(function (k) { if (k !== name) map.removeLayer(BASES[k]); });
    BASES[name].addTo(map);
    baseName = name;
    mapEl.classList.toggle('is-satellite', name === 'satellite');
    document.querySelectorAll('.map-layer-seg button').forEach(function (b) { b.classList.toggle('active', b.dataset.base === name); });
    store('nevet-map-base', name);
  }
  document.querySelectorAll('.map-layer-seg button').forEach(function (b) {
    b.addEventListener('click', function () { setBase(b.dataset.base); });
  });
  setBase(baseName);

  map.pm.setGlobalOptions({ snappable: true, snapDistance: 16, allowSelfIntersection: false });

  function fitShell() {                 // the map fills the screen below the top bar
    var nav = document.querySelector('.topnav');
    shell.style.setProperty('--nav-h', (nav ? nav.offsetHeight : 0) + 'px');
    map.invalidateSize();
  }
  window.addEventListener('resize', fitShell);
  fitShell();

  function updateLabels() { mapEl.classList.toggle('labels-on', map.getZoom() >= 18); mapEl.classList.toggle('labels-areas', map.getZoom() >= 17); }
  map.on('zoomend', updateLabels);

  // ---------------------------------------------------------------- items
  var groups = { area: L.featureGroup().addTo(map), path: L.featureGroup().addTo(map),
                 point: L.featureGroup().addTo(map), asset: L.featureGroup().addTo(map) };
  var items = {};                       // id -> {f: GeoJSON feature, layer}
  var assets = {};                      // asset id -> asset info
  D.assets.forEach(function (a) { assets[a.id] = a; });

  function styleFor(p, selected) {
    var c = p.color || '#5f9e4f';
    if (p.kind === 'area') {
      return { color: c, weight: selected ? 3.5 : 2, opacity: 0.95, fillColor: c, fillOpacity: selected ? 0.42 : 0.24 };
    }
    var dash = p.category === 'irrigation' || p.category === 'cable' ? '6 8' : p.category === 'fence' || p.category === 'barrier' ? '1 8' : p.category === 'queue' ? '2 6' : null;
    return { color: c, weight: (p.category === 'path' || p.category === 'walk' || p.category === 'emergency' ? 6 : 4) + (selected ? 2 : 0), opacity: 0.95, dashArray: dash, lineCap: 'round' };
  }
  function assetDone(p) { var a = p.kind === 'asset' && assets[p.asset_id]; return !!(a && a.done); }
  function pinIcon(p, selected) {
    var cls = 'map-pin' + (selected ? ' is-selected' : '') + (p.kind === 'asset' ? ' is-asset' : '') + (assetDone(p) ? ' is-done' : '');
    var pl = p.place, st = pl && pl.pos && pl.status && STAT[pl.status];
    var badge = st ? '<span class="pin-status" style="--s:' + st.color + '" title="' + esc(st.label) + '"></span>'
                   : pl && pl.hosts_events ? '<span class="pin-status is-venue" title="Hosts events"></span>' : '';
    return L.divIcon({
      className: 'map-pin-wrap', iconSize: [34, 34], iconAnchor: [17, 17],
      html: '<div class="' + cls + '" style="--c:' + esc(p.color || '#4c9a5b') + '">' + svg(kindIcon(p.kind, p.category)) + badge + '</div>'
    });
  }
  var PL = D.places || {}, STAT = {};
  (PL.statuses || []).forEach(function (x) { STAT[x.id] = x; });
  function titleOf(p) { return p.name || p.category_label || 'Map item'; }
  function toLatLngs(coords) { return coords.map(function (c) { return L.latLng(c[1], c[0]); }); }

  function makeLayer(f) {
    var p = f.properties, g = f.geometry, layer;
    if (p.kind === 'area') layer = L.polygon(toLatLngs(g.coordinates[0].slice(0, -1)), styleFor(p));
    else if (p.kind === 'path') layer = L.polyline(toLatLngs(g.coordinates), styleFor(p));
    else layer = L.marker([g.coordinates[1], g.coordinates[0]], { icon: pinIcon(p), title: titleOf(p), riseOnHover: true });
    if (p.name && p.kind !== 'path') {
      layer.bindTooltip(esc(p.name), {
        permanent: true, interactive: false, direction: p.kind === 'area' ? 'center' : 'bottom',
        offset: p.kind === 'area' ? [0, 0] : [0, 15], className: 'map-label map-label-' + p.kind
      });
    }
    layer.on('click', function (e) {
      if (e.originalEvent) L.DomEvent.stopPropagation(e.originalEvent);
      if (mode === 'idle') select(p.id);
    });
    return layer;
  }
  function addItem(f) {
    removeItem(f.id);
    var layer = makeLayer(f);
    groups[f.properties.kind].addLayer(layer);
    items[f.id] = { f: f, layer: layer };
    if (f.properties.kind === 'asset' && assets[f.properties.asset_id]) assets[f.properties.asset_id].pinned = true;
    updateCount();
    return items[f.id];
  }
  function removeItem(id) {
    var it = items[id];
    if (!it) return;
    groups[it.f.properties.kind].removeLayer(it.layer);
    if (it.f.properties.kind === 'asset' && assets[it.f.properties.asset_id]) assets[it.f.properties.asset_id].pinned = false;
    delete items[id];
    updateCount();
  }
  function updateCount() { $('map-count').textContent = Object.keys(items).length; }
  function pinForAsset(assetId) {
    for (var id in items) if (items[id].f.properties.asset_id === assetId) return items[id];
    return null;
  }

  D.features.features.forEach(addItem);
  if (EV && D.background) {                // the garden map underneath, faded and not editable
    var bg = L.featureGroup().addTo(map);
    D.background.features.forEach(function (f) {
      var p = f.properties, g = f.geometry, c = p.color || '#5f9e4f', layer;
      if (p.kind === 'area') layer = L.polygon(toLatLngs(g.coordinates[0].slice(0, -1)), { color: c, weight: 1, opacity: 0.55, fillColor: c, fillOpacity: 0.12, dashArray: '3 4', interactive: false });
      else if (p.kind === 'path') layer = L.polyline(toLatLngs(g.coordinates), { color: c, weight: 3, opacity: 0.45, interactive: false });
      else layer = L.circleMarker([g.coordinates[1], g.coordinates[0]], { radius: 4, color: '#fff', weight: 1.5, fillColor: c, fillOpacity: 0.7, interactive: false });
      if (p.kind === 'area' && p.name) layer.bindTooltip(esc(p.name), { permanent: true, interactive: false, direction: 'center', className: 'map-label map-label-area map-label-bg' });
      bg.addLayer(layer);
    });
    bg.bringToBack();
    groups.background = bg;
  }
  updateLabels();

  // ---------------------------------------------------------------- view
  function sheetPadding() {
    var wide = window.innerWidth >= 820, open = !sheet.hidden;
    var pad = { paddingTopLeft: L.point(30, 80), paddingBottomRight: L.point(30, 90) };
    if (open && wide) pad.paddingTopLeft = L.point(sheet.offsetWidth + 40, 80);
    if (open && !wide) pad.paddingBottomRight = L.point(30, sheet.offsetHeight + 30);
    return pad;
  }
  function boundsOf(layer) {
    return layer.getBounds ? layer.getBounds() : L.latLngBounds([layer.getLatLng(), layer.getLatLng()]);
  }
  function showLayer(layer, maxZoom) {
    var o = sheetPadding(); o.maxZoom = maxZoom || 20;
    map.fitBounds(boundsOf(layer), o);
  }
  function allBounds() {
    var b = L.latLngBounds([]);
    Object.keys(groups).forEach(function (k) { if (k !== 'background' && map.hasLayer(groups[k]) && groups[k].getLayers().length) b.extend(groups[k].getBounds()); });
    return b;
  }
  function goHome(animate) {
    if (EV && Object.keys(items).length) return map.fitBounds(allBounds(), { padding: [50, 50], maxZoom: 20, animate: !!animate });
    if (EV && D.venue) {                 // a new event's map starts at its venue
      var v = D.venue.geometry;
      if (v.type === 'Point') return map.setView([v.coordinates[1], v.coordinates[0]], 19, { animate: !!animate });
      return map.fitBounds(L.polygon(toLatLngs(v.coordinates[0])).getBounds(), { padding: [50, 50], maxZoom: 20, animate: !!animate });
    }
    if (D.home) return map.setView([D.home.lat, D.home.lng], D.home.zoom, { animate: !!animate });
    if (EV && groups.background && groups.background.getLayers().length) return map.fitBounds(groups.background.getBounds(), { padding: [40, 40], maxZoom: 20, animate: !!animate });
    var b = allBounds();
    if (b.isValid()) return map.fitBounds(b, { padding: [40, 40], maxZoom: 20, animate: !!animate });
    map.setView([D.defaultView.lat, D.defaultView.lng], D.defaultView.zoom, { animate: !!animate });
  }
  $('map-home').addEventListener('click', function () { goHome(true); });

  // ---------------------------------------------------------------- toast
  var toastTimer = null, toastUndo = null;
  function toast(text, undo) {
    $('map-toast-text').textContent = text;
    $('map-toast-undo').hidden = !undo;
    toastUndo = undo || null;
    $('map-toast').hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { $('map-toast').hidden = true; toastUndo = null; }, undo ? 9000 : 5000);
  }
  $('map-toast-undo').addEventListener('click', function () {
    var fn = toastUndo;
    $('map-toast').hidden = true; toastUndo = null;
    if (fn) fn();
  });

  // ---------------------------------------------------------------- locate
  var youAreHere = null;
  $('map-locate').addEventListener('click', function () {
    if (!window.isSecureContext) {
      toast('Your browser only shares your location over a secure (https) link. Search for your address instead.');
      return;
    }
    toast('Finding you…');
    map.locate({ setView: true, maxZoom: 19, enableHighAccuracy: true });
  });
  map.on('locationfound', function (e) {
    if (youAreHere) map.removeLayer(youAreHere);
    youAreHere = L.layerGroup([
      L.circle(e.latlng, { radius: e.accuracy, color: '#3d85c6', weight: 1, fillOpacity: 0.08, interactive: false }),
      L.circleMarker(e.latlng, { radius: 7, color: '#fff', weight: 3, fillColor: '#3d85c6', fillOpacity: 1, interactive: false })
    ]).addTo(map);
    toast('You are here (within about ' + Math.round(e.accuracy) + ' m).');
  });
  map.on('locationerror', function () { toast("Couldn't get your location. Allow location access, or search for your address."); });

  // ---------------------------------------------------------------- search
  var searchForm = $('map-search'), searchQ = $('map-search-q'), results = $('map-search-results');
  searchForm.addEventListener('submit', function (e) {
    e.preventDefault();
    var q = searchQ.value.trim();
    if (!q) return;
    results.hidden = false;
    results.innerHTML = '<li class="muted">Searching…</li>';
    var url = 'https://nominatim.openstreetmap.org/search?format=jsonv2&limit=6&q=' + encodeURIComponent(q) +
              '&accept-language=' + encodeURIComponent(navigator.language || 'en');
    fetch(url).then(function (r) { return r.json(); }).then(function (list) {
      if (!list.length) { results.innerHTML = '<li class="muted">Nothing found. Try a street and town.</li>'; return; }
      results.innerHTML = list.map(function (p, i) {
        return '<li><button type="button" data-i="' + i + '">' + esc(p.display_name) + '</button></li>';
      }).join('');
      results.querySelectorAll('button').forEach(function (b) {
        b.addEventListener('click', function () {
          var p = list[+b.dataset.i], bb = p.boundingbox;
          results.hidden = true;
          searchQ.blur();
          if (bb) map.fitBounds([[+bb[0], +bb[2]], [+bb[1], +bb[3]]], { maxZoom: 19 });
          else map.setView([+p.lat, +p.lon], 18);
        });
      });
    }).catch(function () { results.innerHTML = '<li class="muted">Search needs an internet connection.</li>'; });
  });
  searchQ.addEventListener('input', function () { if (!searchQ.value) results.hidden = true; });
  map.on('click', function () { results.hidden = true; });

  // ---------------------------------------------------------------- sheet
  function openSheet(html, cls) {
    sheetBody.innerHTML = html;
    sheet.className = 'map-sheet' + (cls ? ' ' + cls : '');
    sheet.hidden = false;
    $('map-bar').hidden = true;
    sheetBody.scrollTop = 0;
  }
  function closeSheet() {
    sheet.hidden = true;
    sheetBody.innerHTML = '';
    $('map-bar').hidden = false;
  }
  $('sheet-close').addEventListener('click', function () {
    if (editing) cancelEdit(); else closeSheet();
  });

  // ---------------------------------------------------------------- modes
  // idle | draw | place | shape
  var mode = 'idle', drawShape = null, placeCb = null;
  function setHint(text, opts) {
    opts = opts || {};
    $('map-hint-text').innerHTML = text;
    $('hint-undo').hidden = !opts.undo;
    $('hint-done').hidden = !opts.done;
    $('hint-done').textContent = opts.doneLabel || 'Finish';
    $('map-hint').hidden = false;
    $('map-bar').hidden = true;
  }
  function clearHint() {
    $('map-hint').hidden = true;
    $('map-crosshair').hidden = true;
    mapEl.classList.remove('is-placing');
    if (sheet.hidden) $('map-bar').hidden = false;
  }
  function stopModes() {
    if (mode === 'draw') map.pm.disableDraw();
    if (mode === 'place') map.off('click', onPlaceClick);
    mode = 'idle'; drawShape = null; placeCb = null;
    clearHint();
  }
  $('hint-cancel').addEventListener('click', function () {
    if (mode === 'shape') { cancelEdit(); return; }
    stopModes();
  });
  $('hint-undo').addEventListener('click', function () {
    var d = drawShape && map.pm.Draw[drawShape];
    if (d && d._removeLastVertex) d._removeLastVertex();
  });
  $('hint-done').addEventListener('click', function () {
    if (mode === 'draw') {
      var d = map.pm.Draw[drawShape];
      var n = d && d._layer ? d._layer.getLatLngs().length : 0;
      var need = drawShape === 'Polygon' ? 3 : 2;
      if (n < need) { toast('Tap at least ' + need + ' points first.'); return; }
      d._finishShape();
    } else if (mode === 'place') {
      var cb = placeCb; stopModes(); cb(map.getCenter());
    } else if (mode === 'shape') {
      finishShapeEdit();
    }
  });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    if (mode === 'draw' || mode === 'place') stopModes();
    else if (editing) cancelEdit();
    else if (!sheet.hidden) closeSheet();
  });

  function startDraw(kind) {
    closeSheet(); deselect();
    var shape = kind === 'area' ? 'Polygon' : 'Line';
    var color = (CATS[kind][0] || {}).color || '#5f9e4f';
    mode = 'draw'; drawShape = shape;
    map.pm.enableDraw(shape, {
      tooltips: false, snappable: true, allowSelfIntersection: false, finishOn: null,
      templineStyle: { color: color, weight: 3 },
      hintlineStyle: { color: color, weight: 2, dashArray: '5 6' },
      pathOptions: styleFor({ kind: kind, color: color, category: CATS[kind][0].id })
    });
    setHint(kind === 'area'
      ? (EV ? '<strong>Draw the area</strong> (stage, dance floor, parking…).' : '<strong>Draw the bed or area.</strong>') + ' Tap each corner, then tap the first corner or <b>Finish</b>.'
      : (EV ? '<strong>Draw the line</strong> (walkway, barrier, cable…).' : '<strong>Draw the path or line.</strong>') + ' Tap along it, then <b>Finish</b>.', { undo: true, done: true });
  }
  map.on('pm:create', function (e) {
    if (mode !== 'draw') return;
    var kind = drawShape === 'Polygon' ? 'area' : 'path';
    stopModes();
    var cat = CATS[kind][0].id;
    var f = { type: 'Feature', id: null, geometry: e.layer.toGeoJSON().geometry,
              properties: { id: null, kind: kind, category: cat, name: '', notes: '', color: catOf(kind, cat).color, category_label: catOf(kind, cat).label } };
    map.removeLayer(e.layer);
    var layer = makeLayer(f);
    groups[kind].addLayer(layer);
    startEdit({ f: f, layer: layer }, true);
  });

  function onPlaceClick(e) { var cb = placeCb; stopModes(); cb(e.latlng); }
  function startPlace(text, cb) {
    closeSheet(); deselect();
    mode = 'place'; placeCb = cb;
    mapEl.classList.add('is-placing');
    $('map-crosshair').hidden = false;
    setHint(text + ' Tap the map, or move it under the cross and press <b>Place here</b>.', { done: true, doneLabel: 'Place here' });
    setTimeout(function () { map.on('click', onPlaceClick); }, 50);    // not the click that opened this
  }
  function startPoint(cat) {
    var c = catOf('point', cat);
    startPlace('<strong>Where is the ' + esc(c.label.toLowerCase()) + '?</strong>', function (ll) {
      var f = { type: 'Feature', id: null, geometry: { type: 'Point', coordinates: [ll.lng, ll.lat] },
                properties: { id: null, kind: 'point', category: cat, name: '', notes: '', color: c.color, category_label: c.label } };
      var layer = makeLayer(f);
      groups.point.addLayer(layer);
      startEdit({ f: f, layer: layer }, true);
    });
  }
  function startPinAsset(a) {
    startPlace('<strong>Where does ' + esc(a.name) + ' grow?</strong>', function (ll) {
      var moving = !!a.pinned;
      api('POST', D.urls.features, { kind: 'asset', asset_id: a.id, geometry: { type: 'Point', coordinates: [ll.lng, ll.lat] } })
        .then(function (f) { addItem(f); select(f.id); toast((moving ? 'Moved ' : 'Pinned ') + a.name + ' on the map.'); })
        .catch(function (err) { toast(err.message); });
    });
  }

  // ---------------------------------------------------------------- add menu
  function openAdd() {
    deselect();
    var html = EV
      ? '<h2 class="sheet-title">Add to the event map</h2><div class="add-grid">' +
        addBtn('area', 'area', 'Area', 'Stage, dance floor, food, camping, parking…') +
        addBtn('path', 'path', 'Line', 'Walkways, emergency route, barriers, cables') +
        addBtn('point', 'pin', 'Point', 'Entrance, toilets, first aid, water, power…') + '</div>'
      : '<h2 class="sheet-title">Add to the map</h2><div class="add-grid">' +
        addBtn('area', 'area', 'Bed or area', 'Draw its outline') +
        addBtn('path', 'path', 'Path or line', 'Walkways, irrigation, fences') +
        addBtn('point', 'pin', 'Point', 'Tap, compost, tree, Nevet node…') +
        addBtn('asset', 'sprout', 'Plant or worm bin', 'Pin where it grows') + '</div>';
    openSheet(html, 'is-add');
    sheetBody.querySelectorAll('[data-add]').forEach(function (b) {
      b.addEventListener('click', function () {
        var k = b.dataset.add;
        if (k === 'area' || k === 'path') startDraw(k);
        else if (k === 'point') openPointPicker();
        else openAssetPicker();
      });
    });
  }
  function addBtn(kind, icon, title, sub) {
    return '<button type="button" class="add-card" data-add="' + kind + '"><span class="add-icon">' + svg(icon) +
           '</span><span class="add-text"><b>' + title + '</b><small>' + sub + '</small></span></button>';
  }
  function openPointPicker() {
    var html = '<h2 class="sheet-title">What are you adding?</h2><div class="cat-grid">' +
      CATS.point.map(function (c) {
        return '<button type="button" class="cat-card" data-cat="' + c.id + '"><span class="map-pin" style="--c:' + c.color + '">' +
               svg(c.icon) + '</span>' + esc(c.label) + '</button>';
      }).join('') + '</div><button type="button" class="link-btn" data-back>← Back</button>';
    openSheet(html, 'is-add');
    sheetBody.querySelectorAll('[data-cat]').forEach(function (b) {
      b.addEventListener('click', function () { startPoint(b.dataset.cat); });
    });
    sheetBody.querySelector('[data-back]').addEventListener('click', openAdd);
  }
  function openAssetPicker() {
    var list = D.assets;
    var html = '<h2 class="sheet-title">Pin a plant or worm bin</h2>';
    if (!list.length) {
      html += '<p class="muted">No plants yet. <a href="/plants/new">Add a plant</a> first, then pin it here.</p>';
    } else {
      html += '<ul class="asset-pick">' + list.map(function (a) {
        return '<li><button type="button" data-asset="' + a.id + '" class="' + (a.done ? 'is-done' : '') + '">' +
          '<span class="map-pin is-asset" style="--c:' + (a.type === 'worm_bin' ? '#8d6e52' : '#4c9a5b') + '">' + svg(a.type === 'worm_bin' ? 'worm' : 'sprout') + '</span>' +
          '<span class="ap-text"><b>' + esc(a.name) + '</b><small>' + esc([a.variety, a.stage, a.owner].filter(Boolean).join(' · ')) + '</small></span>' +
          '<span class="ap-state">' + (a.pinned ? 'Move pin' : 'Pin') + '</span></button></li>';
      }).join('') + '</ul>';
    }
    html += '<button type="button" class="link-btn" data-back>← Back</button>';
    openSheet(html, 'is-add');
    sheetBody.querySelectorAll('[data-asset]').forEach(function (b) {
      b.addEventListener('click', function () { startPinAsset(assets[+b.dataset.asset]); });
    });
    sheetBody.querySelector('[data-back]').addEventListener('click', openAdd);
  }
  $('open-add').addEventListener('click', function () { if (mode === 'idle') openAdd(); });

  // ---------------------------------------------------------------- select / edit
  var selectedId = null, editing = null;   // editing = {it, isNew, draft, shapeChanged}
  function highlight(it, on) {
    var p = it.f.properties;
    if (p.kind === 'area' || p.kind === 'path') { it.layer.setStyle(styleFor(p, on)); if (on && it.layer.bringToFront) it.layer.bringToFront(); }
    else it.layer.setIcon(pinIcon(p, on));
  }
  function deselect() {
    if (editing) cancelEdit(true);
    if (selectedId && items[selectedId]) highlight(items[selectedId], false);
    selectedId = null;
  }
  function select(id, opts) {
    var it = items[id];
    if (!it) return;
    deselect();
    selectedId = id;
    highlight(it, true);
    startEdit(it, false);
    if (opts && opts.show) showLayer(it.layer, it.f.properties.kind === 'area' ? 20 : 19);
  }

  function previewDraft() {
    var it = editing.it, d = editing.draft;
    var p = Object.assign({}, it.f.properties, { category: d.category, color: d.color || (catOf(it.f.properties.kind, d.category) || {}).color });
    if (p.kind === 'area' || p.kind === 'path') it.layer.setStyle(styleFor(p, true));
    else if (p.kind === 'point') it.layer.setIcon(pinIcon(p, true));
    var m = sheetBody.querySelector('.ed-measure');
    if (m) m.textContent = measureLayer(p.kind, it.layer);
  }

  function startEdit(it, isNew) {
    var p = it.f.properties, kind = p.kind;
    editing = { it: it, isNew: isNew, shapeChanged: false,
                draft: { name: p.name || '', category: p.category, color: p.color, notes: p.notes || '' } };
    var cat = catOf(kind, p.category) || {};
    var measure = measureLayer(kind, it.layer);
    var h = '<div class="ed">';
    h += '<div class="ed-head"><span class="map-pin" style="--c:' + esc(p.color || cat.color) + '" id="ed-icon">' + svg(kindIcon(kind, p.category)) + '</span>' +
         '<div><h2 class="sheet-title">' + esc(isNew ? 'New ' + (cat.label || kind).toLowerCase() : titleOf(p)) + '</h2>' +
         '<p class="ed-sub">' + esc(kind === 'asset' ? (p.category_label + (p.stage ? ' · ' + p.stage : '')) : (cat.label || '')) +
         (measure ? ' · <span class="ed-measure">' + measure + '</span>' : '') + '</p></div></div>';
    if (kind === 'asset') {
      var a = assets[p.asset_id] || {};
      var bits = [p.variety && 'Variety: ' + esc(p.variety), p.owner && 'Grower: ' + esc(p.owner)].filter(Boolean);
      if (bits.length) h += '<p class="ed-info">' + bits.join(' · ') + '</p>';
      h += '<div class="ed-links">' +
           (a.url ? '<a class="btn btn-ghost btn-sm" href="' + esc(a.url) + '">' + svg('open') + ' Open</a>' : '') +
           (a.log_url ? '<a class="btn btn-primary btn-sm" href="' + esc(a.log_url) + '">' + svg('plus') + ' Log an action</a>' : '') + '</div>';
    } else {
      h += '<label class="ed-field"><span>Name</span><input type="text" id="ed-name" maxlength="60" value="' + esc(p.name || '') +
           '" placeholder="' + (EV ? (kind === 'area' ? 'e.g. Main stage' : kind === 'path' ? 'e.g. Way to the parking' : 'e.g. First aid tent') : kind === 'area' ? 'e.g. Tomato bed' : kind === 'path' ? 'e.g. Main drip line' : 'e.g. Big fig tree') + '"></label>';
      h += '<div class="ed-field"><span>Type</span><div class="ed-chips">' + CATS[kind].map(function (c) {
        return '<button type="button" class="chip' + (c.id === p.category ? ' active' : '') + '" data-cat="' + c.id + '" style="--c:' + c.color + '">' + esc(c.label) + '</button>';
      }).join('') + '</div></div>';
      h += '<div class="ed-field"><span>Colour</span><div class="ed-swatches">' +
           '<button type="button" class="sw sw-auto' + (!p.color || p.color === cat.color ? ' active' : '') + '" data-color="" title="Type colour">Auto</button>' +
           PALETTE.map(function (c) { return '<button type="button" class="sw' + (p.color === c && c !== cat.color ? ' active' : '') + '" data-color="' + c + '" style="--c:' + c + '" title="' + c + '"></button>'; }).join('') +
           '</div></div>';
    }
    h += '<label class="ed-field"><span>Notes</span><textarea id="ed-notes" maxlength="500" rows="2" placeholder="Anything worth remembering">' + esc(p.notes || '') + '</textarea></label>';
    if (!isNew && (kind === 'point' || kind === 'area') && PL.api) h += '<div class="pl" id="ed-place"><p class="muted">Loading…</p></div>';
    if (!isNew && p.created_at) {
      h += '<p class="ed-meta">Added' + (p.created_by ? ' by ' + esc(p.created_by) : '') + ' · ' + fmtDate(p.created_at) +
           (p.updated_at ? ' · edited' + (p.updated_by ? ' by ' + esc(p.updated_by) : '') + ' ' + fmtDate(p.updated_at) : '') + '</p>';
    }
    h += '<p class="ed-error" id="ed-error" hidden></p>';
    if (!isNew) {
      h += '<div class="ed-tools"><button type="button" class="btn btn-ghost btn-sm" id="ed-shape">' + svg(kind === 'area' || kind === 'path' ? 'shape' : 'move') + (kind === 'area' || kind === 'path' ? ' Edit shape' : ' Move') + '</button>' +
           '<button type="button" class="btn btn-ghost btn-sm ed-delete" id="ed-delete">' + svg('trash') + (kind === 'asset' ? ' Unpin' : ' Delete') + '</button></div>';
    }
    h += '<div class="ed-actions"><button type="button" class="btn btn-ghost" id="ed-cancel">' + (isNew ? 'Discard' : 'Close') + '</button>' +
         '<button type="button" class="btn btn-primary" id="ed-save">Save</button></div></div>';
    openSheet(h, 'is-edit');

    var nameEl = $('ed-name');
    if (nameEl) nameEl.addEventListener('input', function () { editing.draft.name = nameEl.value; });
    $('ed-notes').addEventListener('input', function () { editing.draft.notes = $('ed-notes').value; });
    sheetBody.querySelectorAll('.ed-chips .chip').forEach(function (b) {
      b.addEventListener('click', function () {
        var oldCat = catOf(kind, editing.draft.category) || {};
        editing.draft.category = b.dataset.cat;
        if (!editing.draft.color || editing.draft.color === oldCat.color) editing.draft.color = null;   // follow the new type's colour
        sheetBody.querySelectorAll('.ed-chips .chip').forEach(function (x) { x.classList.toggle('active', x === b); });
        syncSwatches(); previewDraft(); syncIcon();
      });
    });
    sheetBody.querySelectorAll('.ed-swatches .sw').forEach(function (b) {
      b.addEventListener('click', function () { editing.draft.color = b.dataset.color || null; syncSwatches(); previewDraft(); syncIcon(); });
    });
    $('ed-save').addEventListener('click', saveEdit);
    $('ed-cancel').addEventListener('click', function () { cancelEdit(); });
    if ($('ed-shape')) $('ed-shape').addEventListener('click', startShapeEdit);
    if ($('ed-delete')) $('ed-delete').addEventListener('click', deleteItem);
    if (isNew && nameEl) setTimeout(function () { if (window.innerWidth >= 820) nameEl.focus(); }, 60);
    if ($('ed-place')) loadPlace(p.id);
  }
  function syncSwatches() {
    var d = editing.draft, cat = catOf(editing.it.f.properties.kind, d.category) || {};
    sheetBody.querySelectorAll('.ed-swatches .sw').forEach(function (x) {
      var c = x.dataset.color;
      x.classList.toggle('active', c ? (d.color === c && c !== cat.color) : (!d.color || d.color === cat.color));
    });
  }
  function syncIcon() {
    var d = editing.draft, kind = editing.it.f.properties.kind, cat = catOf(kind, d.category) || {};
    var icon = $('ed-icon');
    if (icon) { icon.style.setProperty('--c', d.color || cat.color); icon.innerHTML = svg(kindIcon(kind, d.category)); }
  }
  function showError(msg) { var e = $('ed-error'); if (e) { e.textContent = msg; e.hidden = false; } else toast(msg); }

  function startShapeEdit() {
    var it = editing.it, kind = it.f.properties.kind;
    mode = 'shape';
    sheet.hidden = true;
    if (kind === 'area' || kind === 'path') {
      it.layer.pm.enable({ allowSelfIntersection: false, snappable: true });
      it.layer.on('pm:edit', onShapeChanged);
      it.layer.on('pm:markerdrag', onShapeDrag);
      setHint('<strong>Drag the corners</strong> to reshape. Drag a middle dot to add a corner; tap a corner to remove it. <span class="hint-measure" id="hint-measure">' + measureLayer(kind, it.layer) + '</span>', { done: true, doneLabel: 'Done' });
    } else {
      it.layer.dragging.enable();
      it.layer.on('dragend', onShapeChanged);
      setHint('<strong>Drag the pin</strong> to where it really is.', { done: true, doneLabel: 'Done' });
    }
    showLayer(it.layer, kind === 'area' ? 21 : 20);
  }
  function onShapeDrag() { var m = $('hint-measure'); if (m && editing) m.textContent = measureLayer(editing.it.f.properties.kind, editing.it.layer); }
  function onShapeChanged() { if (editing) { editing.shapeChanged = true; onShapeDrag(); } }
  function endShapeEdit(it) {
    if (it.layer.pm && it.layer.pm.enabled && it.layer.pm.enabled()) it.layer.pm.disable();
    if (it.layer.dragging && it.layer.dragging.enabled && it.layer.dragging.enabled()) it.layer.dragging.disable();
    it.layer.off('pm:edit', onShapeChanged); it.layer.off('pm:markerdrag', onShapeDrag); it.layer.off('dragend', onShapeChanged);
  }
  function finishShapeEdit() {
    endShapeEdit(editing.it);
    mode = 'idle';
    clearHint();
    sheet.hidden = false; $('map-bar').hidden = true;
    previewDraft();
    if (editing.shapeChanged) saveEdit();            // a moved pin or reshaped bed saves right away
  }

  function saveEdit() {
    var it = editing.it, p = it.f.properties, d = editing.draft, kind = p.kind;
    var body = { notes: d.notes };
    if (kind !== 'asset') { body.name = d.name; body.category = d.category; body.color = d.color || null; }
    if (editing.isNew || editing.shapeChanged) body.geometry = it.layer.toGeoJSON().geometry;
    var btn = $('ed-save'); if (btn) btn.disabled = true;
    var req = editing.isNew
      ? api('POST', D.urls.features, Object.assign({ kind: kind }, body))
      : api('POST', D.urls.features + '/' + p.id, body);
    req.then(function (f) {
      var wasNew = editing.isNew;
      groups[kind].removeLayer(it.layer);
      editing = null;
      var fresh = addItem(f);
      selectedId = f.id;
      highlight(fresh, true);
      startEdit(fresh, false);
      toast(wasNew ? 'Added ' + titleOf(f.properties) + ' to the map.' : 'Saved.');
    }).catch(function (err) { if (btn) btn.disabled = false; showError(err.message); });
  }

  function cancelEdit(keepSheet) {
    if (!editing) return;
    var it = editing.it;
    if (mode === 'shape') { endShapeEdit(it); mode = 'idle'; clearHint(); }
    if (editing.isNew) groups[it.f.properties.kind].removeLayer(it.layer);
    else addItem(it.f);                  // redraw from the saved version (drops unsaved changes)
    editing = null;
    selectedId = null;
    if (!keepSheet) closeSheet();
  }

  function deleteItem() {
    var it = editing.it, p = it.f.properties;
    api('POST', D.urls.features + '/' + p.id + '/delete').then(function () {
      editing = null; selectedId = null;
      removeItem(p.id);
      closeSheet();
      var saved = it.f;
      toast((p.kind === 'asset' ? 'Unpinned ' : 'Removed ') + titleOf(p) + '.', function () {
        api('POST', D.urls.features + '/' + saved.id + '/restore').then(function (f) { addItem(f); toast('Back on the map.'); })
          .catch(function (err) { toast(err.message); });
      });
    }).catch(function (err) { showError(err.message); });
  }

  map.on('click', function () { if (mode === 'idle' && editing && !editing.isNew) { deselect(); closeSheet(); } });

  // ---------------------------------------------------------------- places: venues, points of sale and service
  function money(c, cur) {
    if (c == null) return '';
    var neg = c < 0; c = Math.abs(Math.round(c));
    var s = (cur || PL.currency || '') + Math.floor(c / 100).toLocaleString() + (c % 100 ? '.' + ('0' + c % 100).slice(-2) : '');
    return (neg ? '-' : '') + s;
  }
  function qty(q) { return q == null ? '' : (Math.round(q * 1000) / 1000).toString(); }
  function ago(iso) {
    if (!iso) return '';
    var m = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
    return m < 1 ? 'just now' : m < 60 ? m + ' min ago' : m < 1440 ? Math.round(m / 60) + ' h ago' : fmtDate(iso);
  }
  function placeApi(fid, path, body) { return api(body === undefined ? 'GET' : 'POST', PL.api + fid + (path || ''), body); }
  var place = null;                     // the place open in the sheet
  function loadPlace(fid) {
    placeApi(fid).then(renderPlace).catch(function (err) { var el = $('ed-place'); if (el) el.innerHTML = '<p class="muted">' + esc(err.message) + '</p>'; });
  }
  function syncPlace(d) {                // the pin shows the place's status
    var it = items[d.id];
    if (!it) return;
    it.f.properties.place = { pos: d.pos, hosts_events: d.hosts_events, status: d.status, capacity: d.capacity, hours: d.hours, offer: d.offer };
    if (it.f.properties.kind === 'point') it.layer.setIcon(pinIcon(it.f.properties, selectedId === d.id));
  }
  function plToggle(key, on, title, sub) {
    return '<label class="pl-toggle"><input type="checkbox" data-pl-set="' + key + '"' + (on ? ' checked' : '') + '>' +
           '<span><b>' + title + '</b><small>' + sub + '</small></span></label>';
  }
  function flowLine(f, d) {
    var inbound = f.to_id === d.id, other = inbound ? (f.from_name || (f.from_id ? 'another place' : 'anyone')) : (f.to_name || 'another place');
    var h = '<li class="pl-flow is-' + f.status + '"><span class="pl-flow-dir">' + (inbound ? '⬅' : '➡') + '</span><span class="pl-flow-text"><b>' + esc(f.what) + '</b> ' +
            (inbound ? 'from ' : 'to ') + esc(other) + '<small>' + esc(f.status_label) + ' · ' + ago(f.status === 'done' ? f.done_at : f.created_at) +
            (f.note ? ' · ' + esc(f.note) : '') + '</small></span><span class="pl-flow-act">';
    if (f.status === 'asked' && f.from_id) h += '<button type="button" class="btn btn-ghost btn-sm" data-flow="send" data-id="' + f.id + '">Send</button>';
    if (f.status === 'sent' || f.status === 'asked') h += '<button type="button" class="btn btn-ghost btn-sm" data-flow="arrive" data-id="' + f.id + '">Arrived</button>' +
         '<button type="button" class="btn btn-ghost btn-sm pl-x" data-flow="cancel" data-id="' + f.id + '" title="Cancel">✕</button>';
    return h + '</span></li>';
  }
  function itemForm(d, it) {
    it = it || {};
    return '<form class="pl-form" id="pl-item-form" data-id="' + (it.id || '') + '">' +
      '<div class="pl-row"><label>Name<input name="item" maxlength="40" required value="' + esc(it.item || '') + '" placeholder="e.g. Beer, Ice, Volunteers"></label></div>' +
      '<div class="pl-row"><label>Price (' + esc(d.currency) + ')<input name="price" inputmode="decimal" value="' + (it.price_cents == null ? '' : it.price_cents / 100) + '" placeholder="not for sale"></label>' +
      '<label>Section<input name="section" maxlength="24" value="' + esc(it.section || '') + '" placeholder="e.g. Drinks"></label></div>' +
      '<div class="pl-row"><label>In stock<input name="qty" inputmode="decimal" value="' + qty(it.qty) + '" placeholder="not counted"></label>' +
      '<label>Unit<input name="unit" maxlength="12" value="' + esc(it.unit || '') + '" placeholder="kegs, kg…"></label>' +
      '<label>Low at<input name="low" inputmode="decimal" value="' + qty(it.low) + '" placeholder="—"></label></div>' +
      '<div class="pl-form-actions">' + (it.id ? '<button type="button" class="btn btn-ghost btn-sm ed-delete" data-item-del="' + it.id + '">' + svg('trash') + ' Remove</button>' : '') +
      '<button type="button" class="btn btn-ghost btn-sm" data-item-cancel>Cancel</button><button type="submit" class="btn btn-primary btn-sm">Save</button></div></form>';
  }
  function renderPlace(d) {
    var el = $('ed-place');
    if (!el || !editing || editing.it.f.properties.id !== d.id) return;
    place = d;
    syncPlace(d);
    var h = '<h3 class="pl-title">Place</h3><div class="pl-toggles">';
    if (!EV) h += plToggle('hosts_events', d.hosts_events, '🎪 Hosts events', 'A venue: events can be planned here');
    h += plToggle('pos', d.pos, '🏪 Point of sale or service', 'Its status, stock and register, and supplies from other places');
    h += '</div>';
    if (d.hosts_events) {
      h += '<div class="pl-block"><div class="pl-row"><label>Room for<input type="number" min="0" id="pl-capacity" value="' + (d.capacity == null ? '' : d.capacity) + '" placeholder="people"></label></div>';
      h += '<p class="pl-sub">Events here</p>' + ((d.events || []).length
        ? '<ul class="pl-events">' + d.events.map(function (e) { return '<li><a href="' + esc(e.url) + '">' + esc(e.emoji + ' ' + e.title) + '</a><small>' + esc(e.when) + '</small></li>'; }).join('') + '</ul>'
        : '<p class="muted pl-none">Nothing planned here yet.</p>') +
        '<a class="btn btn-ghost btn-sm" href="' + esc(d.new_event) + '">' + svg('plus') + ' Plan an event here</a></div>';
    }
    if (d.pos) {
      var st = STAT[d.status];
      h += '<div class="pl-block"><p class="pl-sub">How it’s doing' + (d.status_at ? ' <small>· ' + ago(d.status_at) + '</small>' : '') + '</p><div class="pl-status">' +
           (PL.statuses || []).map(function (x) {
             return '<button type="button" class="chip' + (x.id === d.status ? ' active' : '') + '" data-status="' + x.id + '" style="--c:' + x.color + '">' + esc(x.label) + '</button>';
           }).join('') + '</div>' +
           '<input class="pl-note" id="pl-note" maxlength="120" placeholder="' + (st ? 'Note: ' + esc(d.status_note || 'what’s up? (optional)') : 'A note with it (optional)') + '">';
      if (d.sales) h += '<p class="pl-stats"><b>' + money(d.sales.sales_cents, d.currency) + '</b> sold today · ' + d.sales.orders + ' sale' + (d.sales.orders === 1 ? '' : 's') +
                       (d.sales.open_tabs ? ' · ' + d.sales.open_tabs + ' open tab' + (d.sales.open_tabs === 1 ? '' : 's') : '') + '</p>';
      h += '<div class="pl-btns"><a class="btn btn-primary btn-sm" href="' + esc(d.till) + '">' + svg('till') + ' Open the register</a>' +
           (D.urls.control ? '<a class="btn btn-ghost btn-sm" href="' + esc(D.urls.control) + '">🎛️ Control room</a>' : '') + '</div>';
      h += '<p class="pl-sub">Crew</p><p class="pl-crew">' + (d.crew.length ? d.crew.map(function (c) { return esc(c.name); }).join(', ') : '<span class="muted">Nobody yet: anyone can use the register.</span>') +
           (d.is_crew ? ' <button type="button" class="link-btn pl-join" data-crew="0">Leave the crew</button>'
                      : !d.crew.length ? ' <button type="button" class="link-btn pl-join" data-crew="1">Join the crew</button>' : '') + '</p>';
      if (d.crew.length && !d.can_run) h += '<p class="muted pl-none">Only the crew use its register. Ask one of them to add you.</p>';
      if (d.can_run && d.crew.length && (d.heroes || []).length) h += '<div class="pl-row pl-add-crew"><label>Add someone to the crew<select id="pl-add-crew"><option value="">Pick a hero…</option>' +
           d.heroes.map(function (x) { return '<option value="' + x.id + '">' + esc(x.name) + '</option>'; }).join('') + '</select></label></div>';
      h += '<p class="pl-sub">What it has</p>';
      if (d.items.length) {
        h += '<ul class="pl-items">' + d.items.map(function (it) {
          var stock = it.qty == null ? '' : '<span class="pl-qty' + (it.out ? ' is-out' : it.low_now ? ' is-low' : '') + '">' + qty(it.qty) + (it.unit ? ' ' + esc(it.unit) : '') + '</span>';
          return '<li><button type="button" class="pl-iname" data-item-edit="' + it.id + '"><b>' + esc(it.item) + '</b><small>' +
                 [it.price_cents == null ? '' : money(it.price_cents, d.currency), it.sold_today ? it.sold_today + ' today' : ''].filter(Boolean).join(' · ') + '</small></button>' + stock +
                 '<button type="button" class="pl-tap" data-tap="' + it.id + '" title="One more sold or served">+1</button></li>';
        }).join('') + '</ul>';
      } else h += '<p class="muted pl-none">Nothing yet. Add what it sells or keeps (drinks, ice, tokens, volunteers…), or start from a menu in the register.</p>';
      h += '<div id="pl-item-slot"></div><button type="button" class="link-btn" data-item-add>+ Add an item</button>';
      h += '<p class="pl-sub">Supplies</p>';
      if ((d.flows || []).length) h += '<ul class="pl-flows">' + d.flows.map(function (f) { return flowLine(f, d); }).join('') + '</ul>';
      var others = '<option value="">Anyone</option>' + d.others.map(function (o) { return '<option value="' + o.id + '">' + esc(o.name) + '</option>'; }).join('');
      h += '<details class="pl-more"><summary>Ask for supplies, or send some</summary><form class="pl-form" id="pl-flow-form">' +
           '<div class="pl-seg"><label><input type="radio" name="dir" value="ask" checked> Ask for</label><label><input type="radio" name="dir" value="send"> Send to</label></div>' +
           '<div class="pl-row"><label>What<input name="item" maxlength="40" required list="pl-names" placeholder="e.g. Beer, Ice, Volunteers"></label></div>' +
           '<datalist id="pl-names">' + d.items.map(function (it) { return '<option value="' + esc(it.item) + '">'; }).join('') + '</datalist>' +
           '<div class="pl-row"><label>How many<input name="qty" inputmode="decimal" required placeholder="2"></label><label>Unit<input name="unit" maxlength="12" placeholder="kegs"></label></div>' +
           '<div class="pl-row"><label><span id="pl-other-label">From</span><select name="other">' + others + '</select></label></div>' +
           '<div class="pl-row"><label>Note<input name="note" maxlength="200" placeholder="(optional)"></label></div>' +
           '<div class="pl-form-actions"><button type="submit" class="btn btn-primary btn-sm">Send the request</button></div></form></details>';
      h += '<details class="pl-more"><summary>Hours, what it offers, member discount</summary><form class="pl-form" id="pl-details">' +
           '<div class="pl-row"><label>Opening hours<input name="hours" maxlength="80" value="' + esc(d.hours) + '" placeholder="e.g. 18:00–02:00"></label></div>' +
           '<div class="pl-row"><label>What it offers<textarea name="offer" maxlength="500" rows="2" placeholder="Menu, prices, what to find here">' + esc(d.offer) + '</textarea></label></div>' +
           '<div class="pl-row"><label>Member discount %<input name="member_discount" inputmode="decimal" value="' + (d.member_discount || '') + '" placeholder="0"></label>' +
           '<label>Currency<input name="currency" maxlength="4" value="' + esc(d.currency) + '"></label></div>' +
           '<div class="pl-row"><label>Receipt note<input name="receipt_note" maxlength="200" value="' + esc(d.receipt_note) + '" placeholder="Thank you! See you soon"></label></div>' +
           '<div class="pl-form-actions"><button type="submit" class="btn btn-primary btn-sm">Save</button></div></form></details></div>';
    }
    el.innerHTML = h;
    bindPlace(el, d);
  }
  function placeDo(promise, msg) {
    return promise.then(function (d) { renderPlace(d); if (msg) toast(msg); refreshBoard(); }).catch(function (err) { toast(err.message); });
  }
  function formData(form) {
    var o = {};
    Array.prototype.forEach.call(form.elements, function (x) { if (x.name && (x.type !== 'radio' || x.checked)) o[x.name] = x.value; });
    return o;
  }
  function bindPlace(el, d) {
    el.querySelectorAll('[data-pl-set]').forEach(function (cb) {
      cb.addEventListener('change', function () { var b = {}; b[cb.dataset.plSet] = cb.checked; placeDo(placeApi(d.id, '', b)); });
    });
    var cap = $('pl-capacity');
    if (cap) cap.addEventListener('change', function () { placeDo(placeApi(d.id, '', { capacity: cap.value }), 'Saved.'); });
    el.querySelectorAll('[data-status]').forEach(function (b) {
      b.addEventListener('click', function () { placeDo(placeApi(d.id, '/status', { status: b.dataset.status, note: $('pl-note').value }), (STAT[b.dataset.status] || {}).label + '.'); });
    });
    el.querySelectorAll('[data-crew]').forEach(function (b) {
      b.addEventListener('click', function () { placeDo(placeApi(d.id, '/crew', { join: b.dataset.crew === '1' })); });
    });
    var addCrew = $('pl-add-crew');
    if (addCrew) addCrew.addEventListener('change', function () {
      if (addCrew.value) placeDo(placeApi(d.id, '/crew', { join: true, grower_id: +addCrew.value }), 'Added to the crew.');
    });
    el.querySelectorAll('[data-tap]').forEach(function (b) {
      b.addEventListener('click', function () { placeDo(placeApi(d.id, '/items/' + b.dataset.tap + '/tap', { n: 1 })); });
    });
    function openItemForm(it) {
      var slot = $('pl-item-slot');
      slot.innerHTML = itemForm(d, it);
      var f = $('pl-item-form');
      f.querySelector('[name=item]').focus();
      f.addEventListener('submit', function (e) {
        e.preventDefault();
        placeDo(placeApi(d.id, '/items' + (f.dataset.id ? '/' + f.dataset.id : ''), formData(f)), 'Saved.');
      });
      f.querySelector('[data-item-cancel]').addEventListener('click', function () { slot.innerHTML = ''; });
      var del = f.querySelector('[data-item-del]');
      if (del) del.addEventListener('click', function () { placeDo(placeApi(d.id, '/items/' + del.dataset.itemDel + '/delete', {}), 'Removed.'); });
    }
    el.querySelectorAll('[data-item-edit]').forEach(function (b) {
      b.addEventListener('click', function () { openItemForm(d.items.filter(function (x) { return x.id === +b.dataset.itemEdit; })[0]); });
    });
    var add = el.querySelector('[data-item-add]');
    if (add) add.addEventListener('click', function () { openItemForm(null); });
    el.querySelectorAll('[data-flow]').forEach(function (b) {
      b.addEventListener('click', function () {
        var body = b.dataset.from ? { from_id: +b.dataset.from } : {};
        api('POST', PL.flows + '/' + b.dataset.id + '/' + b.dataset.flow, body)
          .then(function () { loadPlace(d.id); refreshBoard(); toast(b.dataset.flow === 'arrive' ? 'Arrived: the stock is updated.' : b.dataset.flow === 'send' ? 'On the way.' : 'Cancelled.'); })
          .catch(function (err) { toast(err.message); });
      });
    });
    var ff = $('pl-flow-form');
    if (ff) {
      ff.querySelectorAll('[name=dir]').forEach(function (r) {
        r.addEventListener('change', function () {
          var send = ff.querySelector('[name=dir]:checked').value === 'send';
          $('pl-other-label').textContent = send ? 'To' : 'From';
          ff.querySelector('[name=other] option[value=""]').hidden = send;
          if (send && !ff.elements.other.value && d.others.length) ff.elements.other.value = d.others[0].id;
          ff.querySelector('[type=submit]').textContent = send ? 'Send them' : 'Send the request';
        });
      });
      ff.addEventListener('submit', function (e) {
        e.preventDefault();
        var o = formData(ff), send = o.dir === 'send';
        if (send && !o.other) { toast('Pick where they go.'); return; }
        var body = { item: o.item, qty: o.qty, unit: o.unit, note: o.note,
                     to_id: send ? +o.other : d.id, from_id: send ? d.id : (o.other ? +o.other : null), send: send };
        api('POST', PL.flows, body).then(function () { loadPlace(d.id); refreshBoard(); toast(send ? 'On the way.' : 'Asked. It’s on the control room’s board.'); })
          .catch(function (err) { toast(err.message); });
      });
    }
    var det = $('pl-details');
    if (det) det.addEventListener('submit', function (e) { e.preventDefault(); placeDo(placeApi(d.id, '', formData(det)), 'Saved.'); });
  }

  // supplies on the move: arrows between places, kept up to date with the board
  var flowLayer = L.layerGroup().addTo(map), boardTimer = null;
  var FLOW_COLOR = { asked: '#e69138', sent: '#3d85c6', done: '#4c9a5b' };
  function drawFlows(b) {
    flowLayer.clearLayers();
    var at = {};
    (b.places || []).forEach(function (p) { at[p.id] = p.center; });
    (b.flows || []).forEach(function (f) {
      var a = at[f.from_id], z = at[f.to_id];
      if (!a || !z || f.status === 'cancelled') return;
      var A = L.latLng(a[1], a[0]), Z = L.latLng(z[1], z[0]), c = FLOW_COLOR[f.status] || '#888';
      var line = L.polyline([A, Z], { color: c, weight: f.status === 'done' ? 3 : 4, opacity: f.status === 'done' ? 0.45 : 0.9,
                                      dashArray: f.status === 'asked' ? '2 9' : f.status === 'sent' ? '10 8' : null, className: 'flow-line is-' + f.status });
      var mid = L.latLng(A.lat + (Z.lat - A.lat) * 0.6, A.lng + (Z.lng - A.lng) * 0.6);
      var ang = Math.atan2(-(Z.lat - A.lat), (Z.lng - A.lng) * Math.cos(rad(A.lat))) * 180 / Math.PI;
      var head = L.marker(mid, { interactive: true, keyboard: false, icon: L.divIcon({ className: 'flow-head-wrap', iconSize: [22, 22], iconAnchor: [11, 11],
        html: '<div class="flow-head" style="--c:' + c + ';transform:rotate(' + ang.toFixed(1) + 'deg)">' + svg('arrow') + '</div>' }) });
      var tip = esc(f.what) + ' · ' + esc(f.status_label) + '<br><small>' + esc((f.from_name || '?') + ' → ' + (f.to_name || '?')) + '</small>';
      line.bindTooltip(tip, { sticky: true, className: 'flow-tip' });
      head.bindTooltip(tip, { className: 'flow-tip' });
      head.on('click', function () { if (mode === 'idle') select(f.to_id); });
      flowLayer.addLayer(line); flowLayer.addLayer(head);
    });
  }
  function refreshBoard() {
    if (!D.urls.board) return;
    api('GET', D.urls.board).then(function (b) {
      drawFlows(b);
      (b.places || []).forEach(function (p) {
        var it = items[p.id];
        if (!it) return;
        var old = it.f.properties.place || {};
        if (old.status !== p.status || old.pos !== p.pos || old.hosts_events !== p.hosts_events) syncPlace(p);
      });
    }).catch(function () { /* offline for a moment: try again next time */ });
  }
  function hasPlaces() {
    return Object.keys(items).some(function (id) { var pl = items[id].f.properties.place; return pl && (pl.pos || pl.hosts_events); });
  }
  if (D.urls.board) {
    refreshBoard();
    boardTimer = setInterval(function () { if (!document.hidden && hasPlaces()) refreshBoard(); }, 20000);
  }

  // ---------------------------------------------------------------- garden list
  var hidden = {};
  function openList() {
    deselect();
    var by = { area: [], path: [], point: [], asset: [] };
    Object.keys(items).forEach(function (id) { var it = items[id]; by[it.f.properties.kind].push(it); });
    var totArea = by.area.reduce(function (s, it) { return s + areaM2(flatLatLngs(it.layer)); }, 0);
    var totLen = by.path.reduce(function (s, it) { return s + lengthM(flatLatLngs(it.layer)); }, 0);
    var pinned = D.assets.filter(function (a) { return a.pinned; }).length;
    var rows = [
      ['area', 'area', EV ? 'Areas' : 'Beds & areas', by.area.length, by.area.length ? fmtArea(totArea) : ''],
      ['path', 'path', EV ? 'Lines' : 'Paths & lines', by.path.length, by.path.length ? fmtLen(totLen) : ''],
      ['point', 'pin', 'Points', by.point.length, '']
    ];
    if (!EV) rows.push(['asset', 'sprout', 'Plants & bins', pinned, D.assets.length ? pinned + ' of ' + D.assets.length + ' pinned' : '']);
    else rows.push(['background', 'tools', 'The garden underneath', D.background ? D.background.features.length : 0, 'faded, for reference']);
    if (D.urls.board) rows.push(['flows', 'arrow', 'Supplies on the move', flowLayer.getLayers().length / 2, 'arrows between places']);
    var h = EV ? '<h2 class="sheet-title">' + esc(EV.emoji + ' ' + EV.title) + '</h2><p class="muted" style="margin:-4px 0 10px">' + esc(EV.when) + ' · <a href="' + esc(EV.url) + '">back to the event</a></p>'
               : '<h2 class="sheet-title">Garden map</h2>';
    if (EV && !Object.keys(items).length) {
      h += '<div class="map-intro"><p><b>Map the event in three steps:</b></p><ol>' +
           '<li>The garden map is underneath (faded). Search above or tap the location button if the event is somewhere else.</li>' +
           '<li>Tap <b>Add to map</b>: draw the stage, dance floor, food, camping and parking areas, the walkways and the emergency route.</li>' +
           '<li>Pin the entrance, toilets, first aid, drinking water, power and the meeting point.</li></ol></div>';
    } else if (!Object.keys(items).length) {
      h += '<div class="map-intro"><p><b>Map your garden in three steps:</b></p><ol>' +
           '<li>Find your garden: search above, or tap the location button.</li>' +
           '<li>Tap <b>Add to map</b> to draw beds, paths and points, and pin your plants.</li>' +
           (D.isAdmin ? '<li>Save the garden’s spot (below) so the map always opens there.</li>' : '<li>The admin can save the garden’s spot so the map always opens there.</li>') +
           '</ol></div>';
    }
    h += '<div class="kind-rows">' + rows.map(function (r) {
      return '<label class="kind-row"><input type="checkbox" data-kind="' + r[0] + '"' + (hidden[r[0]] ? '' : ' checked') + '>' +
             '<span class="kind-icon">' + svg(r[1]) + '</span><span class="kind-name">' + r[2] + '</span>' +
             '<span class="kind-n">' + r[3] + '</span><small class="kind-sub">' + r[4] + '</small></label>';
    }).join('') + '</div>';
    var all = by.area.concat(by.path, by.point, by.asset);
    if (all.length) {
      h += '<ul class="item-list">' + all.map(function (it) {
        var p = it.f.properties, cat = catOf(p.kind, p.category) || {};
        var meas = measureLayer(p.kind, it.layer);
        return '<li><button type="button" data-id="' + p.id + '"><span class="map-pin sm' + (p.kind === 'asset' ? ' is-asset' : '') + '" style="--c:' + esc(p.color || cat.color) + '">' +
               svg(kindIcon(p.kind, p.category)) + '</span><span class="il-text"><b>' + esc(titleOf(p)) + '</b><small>' +
               esc(p.name ? (p.category_label || '') : '') + (p.name && meas ? ' · ' : '') + meas + '</small></span></button></li>';
      }).join('') + '</ul>';
    }
    var nPlaces = Object.keys(items).filter(function (id) { var pl = items[id].f.properties.place; return pl && (pl.pos || pl.hosts_events); }).length;
    h += '<div class="list-foot">';
    if (D.urls.control) h += '<a class="btn btn-primary btn-sm" href="' + esc(D.urls.control) + '">🎛️ Control room' + (nPlaces ? ' (' + nPlaces + ' place' + (nPlaces === 1 ? '' : 's') + ')' : '') + '</a>';
    if (D.isAdmin && !EV) h += '<button type="button" class="btn btn-ghost btn-sm" id="set-home">' + svg('tools') + ' Save this view as the garden’s spot</button>';
    h += '<a class="btn btn-ghost btn-sm" href="' + D.urls.export + '">' + (EV ? 'Download the event map (.geojson)' : 'Download map (.geojson)') + '</a></div>';
    h += '<details class="removed" id="removed"><summary>Recently removed</summary><ul class="removed-list" id="removed-list"><li class="muted">Loading…</li></ul></details>';
    openSheet(h, 'is-list');

    sheetBody.querySelectorAll('.kind-row input').forEach(function (cb) {
      cb.addEventListener('change', function () {
        var k = cb.dataset.kind;
        hidden[k] = !cb.checked;
        var layer = k === 'flows' ? flowLayer : groups[k];
        if (cb.checked) layer.addTo(map); else map.removeLayer(layer);
      });
    });
    sheetBody.querySelectorAll('.item-list button').forEach(function (b) {
      b.addEventListener('click', function () {
        var it = items[+b.dataset.id];
        if (it && hidden[it.f.properties.kind]) { hidden[it.f.properties.kind] = false; groups[it.f.properties.kind].addTo(map); }
        select(+b.dataset.id, { show: true });
      });
    });
    if ($('set-home')) $('set-home').addEventListener('click', function () {
      var c = map.getCenter();
      api('POST', D.urls.home, { lat: c.lat, lng: c.lng, zoom: map.getZoom() })
        .then(function (r) { D.home = r.home; toast('Saved. The map now opens here for everyone.'); })
        .catch(function (err) { toast(err.message); });
    });
    $('removed').addEventListener('toggle', function () { if ($('removed').open) loadRemoved(); });
  }
  function loadRemoved() {
    var ul = $('removed-list');
    api('GET', D.urls.deleted).then(function (r) {
      if (!r.features.length) { ul.innerHTML = '<li class="muted">Nothing removed lately.</li>'; return; }
      ul.innerHTML = r.features.map(function (f) {
        var p = f.properties;
        return '<li><span>' + esc(titleOf(p)) + ' <small class="muted">' + esc(p.category_label || '') + ' · ' + fmtDate(f.properties.deleted_at || p.updated_at) + '</small></span>' +
               '<button type="button" class="btn btn-ghost btn-sm" data-restore="' + p.id + '">Restore</button></li>';
      }).join('');
      ul.querySelectorAll('[data-restore]').forEach(function (b) {
        b.addEventListener('click', function () {
          api('POST', D.urls.features + '/' + b.dataset.restore + '/restore').then(function (f) {
            addItem(f); b.closest('li').remove(); toast(titleOf(f.properties) + ' is back on the map.');
          }).catch(function (err) { toast(err.message); });
        });
      });
    }).catch(function (err) { ul.innerHTML = '<li class="muted">' + esc(err.message) + '</li>'; });
  }
  $('open-list').addEventListener('click', function () { if (mode === 'idle') openList(); });

  // ---------------------------------------------------------------- start
  goHome(false);
  if (D.focusPlace && items[D.focusPlace]) {     // /map?place=ID: a venue or point of sale from an event or the register
    setTimeout(function () { select(D.focusPlace, { show: true }); }, 50);
  } else if (D.focus) {                // /map?asset=ID from a plant page
    var pin = pinForAsset(D.focus);
    if (pin) setTimeout(function () { select(pin.f.id, { show: true }); }, 50);
    else if (assets[D.focus]) setTimeout(function () { startPinAsset(assets[D.focus]); }, 50);
  } else if (!Object.keys(items).length && (!D.home || EV)) {
    openList();                        // first visit: show how to start
  }
  window.NevetMap = { map: map, items: items, flows: flowLayer, refreshBoard: refreshBoard };   // handy for debugging (and the tests)
})();
