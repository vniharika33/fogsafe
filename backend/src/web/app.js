/* FogSafe front end: plain JavaScript + Leaflet, no build step. */
(function () {
  "use strict";
  const API = (window.ROADRISK_API || "").replace(/\/$/, "");
  const IST_MS = 5.5 * 3600 * 1000;
  const $ = (id) => document.getElementById(id);
  const state = { mode: "trip", scenario: "live", data: null, trip: null, selected: null,
    map: null, layers: null, car: null, timer: null };
  const CITY_NAMES = ["Delhi", "Noida", "Greater Noida", "Gurugram", "Ghaziabad", "Faridabad", "Agra",
    "Mathura", "Aligarh", "Jewar", "Jaipur", "Alwar", "Chandigarh", "Ambala", "Panipat", "Karnal", "Sonipat",
    "Rohtak", "Hisar", "Ludhiana", "Amritsar", "Jalandhar", "Lucknow", "Kanpur", "Prayagraj", "Varanasi",
    "Patna", "Meerut", "Dehradun", "Haridwar", "Bareilly", "Moradabad", "Gwalior", "Etawah", "Firozabad",
    "Bhopal", "Indore", "Kolkata", "Mumbai", "Pune", "Hyderabad", "Bengaluru", "Chennai", "Ahmedabad"];

  // ---------- time helpers (always India time, whatever the browser's zone) ----------
  const fmtTime = (unix) => new Date(unix * 1000).toLocaleTimeString("en-IN",
    { timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit" });
  const fmtDay = (unix) => new Date(unix * 1000).toLocaleDateString("en-IN",
    { timeZone: "Asia/Kolkata", weekday: "short", day: "numeric", month: "short" });
  function toInputValue(unix) {
    const d = new Date(unix * 1000 + IST_MS);
    return d.toISOString().slice(0, 16);
  }
  function fromInputValue(v) {
    if (!v) return Math.floor(Date.now() / 1000);
    const [date, time] = v.split("T");
    const [y, m, d] = date.split("-").map(Number);
    const [hh, mm] = time.split(":").map(Number);
    return Math.floor((Date.UTC(y, m - 1, d, hh, mm) - IST_MS) / 1000);
  }
  const levelOf = (s) => (s < 25 ? "low" : s < 50 ? "moderate" : s < 75 ? "high" : "severe");
  const COLORS = { low: "#3fb37f", moderate: "#e7c53b", high: "#f08a3c", severe: "#e5484d" };
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  // ---------- map ----------
  function initMap() {
    if (!window.L) {
      $("map").innerHTML = '<p style="padding:20px;color:#93a4b6">The map library could not load (no internet?). The stretch list below still works.</p>';
      return;
    }
    state.map = L.map("map", { zoomControl: true }).setView([27.85, 77.75], 9);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18, attribution: "&copy; OpenStreetMap contributors",
    }).addTo(state.map);
    state.layers = L.layerGroup().addTo(state.map);
  }

  function drawMap(data) {
    if (!state.map) return;
    state.layers.clearLayers();
    const all = [];
    data.segments.forEach((s) => {
      const lvl = s.risk.level;
      const line = L.polyline(s.path, { color: COLORS[lvl], weight: lvl === "low" ? 6 : 9, opacity: 0.95 });
      line.bindTooltip(`<b>${esc(s.name)}</b><br>${lvl} risk (${s.risk.score}/100) at ${fmtTime(s.eta)}<br>` +
        `Safe speed ${s.safe_speed_kmh} km/h · confidence ${s.confidence.label}`);
      line.on("click", () => {
        const el = document.querySelector(`[data-seg="${s.id}"]`);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
      });
      line.addTo(state.layers);
      all.push(...s.path);
    });
    data.blackspots.forEach((b) => {
      const icon = L.divIcon({ className: "", html: '<span style="color:#ff6b6b;font-size:20px;text-shadow:0 0 3px #000">▲</span>', iconSize: [20, 20], iconAnchor: [10, 12] });
      L.marker([b.lat, b.lon], { icon }).bindPopup(
        `<b>${esc(b.name)}</b><br>Severity ${b.severity}/3<br>${esc(b.why)}<br><i>${esc(b.source)}</i>`
      ).addTo(state.layers);
    });
    (data.others || []).forEach((o) => {
      const line = L.polyline(o.path, { color: "#8a9bb0", weight: 5, opacity: 0.55, dashArray: "8 8" });
      line.bindTooltip(`${esc(o.label)}: click to view this route`);
      line.on("click", () => selectRoute(o.id));
      line.addTo(state.layers);
      line.bringToBack();
      all.push(...o.path);
    });
    let start, end;
    if (data.route.start) { start = data.route.start; end = data.route.end; }
    else {
      const wp = data.route.waypoints;
      start = data.route.direction === "delhi_to_agra" ? wp[0] : wp[wp.length - 1];
      end = data.route.direction === "delhi_to_agra" ? wp[wp.length - 1] : wp[0];
    }
    L.circleMarker([start[0], start[1]], { radius: 7, color: "#fff", fillColor: "#5aa9ff", fillOpacity: 1 })
      .bindTooltip("Start: " + start[2]).addTo(state.layers);
    L.circleMarker([end[0], end[1]], { radius: 7, color: "#fff", fillColor: "#fff", fillOpacity: 1 })
      .bindTooltip("End: " + end[2]).addTo(state.layers);
    if (all.length) state.map.fitBounds(all, { padding: [20, 20] });
  }

  // ---------- panels ----------
  function drawBadge(data) {
    const b = $("modeBadge");
    const m = data.data.mode;
    b.className = "badge " + m;
    const approx = data.data.routing === "approximate" ? " · approximate routes" : "";
    if (m === "live") b.textContent = `Live data · updated ${fmtTime(data.data.weather_at)}${approx}`;
    else if (m === "partial") b.textContent = "Partly live: one feed failed, demo values fill the gap";
    else b.textContent = (data.request.scenario === "demo" ? "Demo scenario (synthetic foggy night)" : "Live feeds unreachable: showing demo scenario") + approx;
  }

  function drawSummary(data) {
    const s = data.summary;
    const lvl = levelOf(s.route_score);
    const confs = data.segments.map((x) => x.confidence.value);
    const cmin = Math.min(...confs), cmax = Math.max(...confs);
    const worst = data.segments.find((x) => x.id === s.worst.id);
    let best = "";
    const bd = data.best_departure && data.best_departure.best;
    if (bd && bd.route_score + 8 < s.route_score) {
      best = `<p class="hint">Leaving at <b>${fmtTime(bd.depart)}</b> (${fmtDay(bd.depart)}) instead would bring the route to <b class="lvl-${levelOf(bd.route_score)}">${levelOf(bd.route_score)}</b> risk.</p>`;
    }
    let errs = data.data.mode === "partial" ? `<p class="hint">One data feed couldn't be reached, so demo values fill that gap.</p>` : "";
    if (data.data.routing === "approximate") errs += `<p class="hint">The routing service couldn't be reached, so these are approximate lines between the two places, not real roads.</p>`;
    $("summary").innerHTML = `
      <h3>Your trip: ${esc(data.route.direction_label)}, leaving ${fmtTime(data.request.depart)} ${fmtDay(data.request.depart)}</h3>
      <div class="big lvl-${lvl}">${lvl} risk</div>
      <div class="kv">
        <span>Worst stretch</span><span>${esc(s.worst.name)} at ${worst ? fmtTime(worst.eta) : ""} (${s.worst.score}/100)</span>
        <span>Stretches</span><span>${s.levels.severe} severe · ${s.levels.high} high · ${s.levels.moderate} moderate · ${s.levels.low} low</span>
        <span>Drive time</span><span>${s.planned_minutes} min planned, ${s.safe_minutes} min at safe speeds (+${s.extra_minutes_at_safe_speed})</span>
        <span>Confidence</span><span>${Math.round(cmin * 100)}–${Math.round(cmax * 100)}%</span>
      </div>${best}${errs}`;
  }

  function drawDepartures(data) {
    const box = $("depBars");
    box.innerHTML = "";
    const bd = data.best_departure;
    if (!bd) { $("depHint").textContent = "No forecast for other times."; return; }
    const reqHour = Math.floor(data.request.depart / 3600);
    bd.options.forEach((o) => {
      const b = document.createElement("button");
      b.type = "button";
      b.style.height = Math.max(6, o.route_score) + "%";
      b.style.background = COLORS[levelOf(o.route_score)];
      if (Math.floor(o.depart / 3600) === reqHour) b.classList.add("sel");
      b.title = `${fmtTime(o.depart)}: route score ${o.route_score}/100`;
      const lab = document.createElement("span");
      lab.textContent = fmtTime(o.depart).replace(":00", "");
      b.appendChild(lab);
      b.onclick = () => { $("depart").value = toInputValue(o.depart); load(); };
      box.appendChild(b);
    });
    $("depHint").textContent = `Each bar is a departure time; shorter is safer. Best: ${fmtTime(bd.best.depart)}. Tap a bar to plan for it.`;
  }

  function drawStretches(data) {
    $("stretches").innerHTML = data.segments.map((s) => {
      const i = s.inputs, sc = s.scores;
      const reasons = s.confidence.reasons.length ? " · " + s.confidence.reasons.map(esc).join("; ") : "";
      return `<div class="stretch" data-seg="${s.id}">
        <div><span class="pill ${s.risk.level}">${s.risk.level}</span>
          <div class="meta" style="margin-top:6px">${s.risk.score}/100<br>km ${s.from_start_km}–${s.to_km}<br>${fmtTime(s.eta)}</div></div>
        <div>
          <b>${esc(s.name)}</b>
          <div class="advice">${esc(s.advice)}</div>
          <div class="facts">
            <span>Visibility <b>${i.effective_visibility_m ?? "?"} m</b></span>
            <span>PM2.5 <b>${i.pm25 ?? "?"}</b> (${esc(i.aqi_band)})</span>
            <span>Temp/dew point <b>${i.temperature_c ?? "?"}° / ${i.dew_point_c ?? "?"}°</b></span>
            <span>Wind <b>${i.wind_kmh ?? "?"} km/h</b></span>
            <span>Fog ${sc.fog} · Smog ${sc.smog ?? "?"} · Blackspot ${sc.blackspot}</span>
          </div>
          <div class="conf">Confidence: <b>${s.confidence.label}</b> (${Math.round(s.confidence.value * 100)}%)${reasons}${s.advice_source === "bedrock" ? " · wording by Amazon Bedrock" : ""}</div>
        </div>
        <div class="speed"><div class="n">${s.safe_speed_kmh}</div><div class="u">km/h max</div></div>
      </div>`;
    }).join("");
    $("bsNote").textContent = data.data.blackspot_note;
  }

  // ---------- any-route mode ----------
  function drawRoutes(trip) {
    $("routes").innerHTML = `<h3>${esc(trip.from.name)} to ${esc(trip.to.name)}: ${trip.routes.length} route${trip.routes.length > 1 ? "s" : ""}</h3>` +
      trip.routes.map((r) => {
        const lvl = levelOf(r.summary.route_score);
        const tags = r.tags.map((t) => `<span class="${t}">${t}</span>`).join("");
        const why = r.id === trip.recommended && trip.routes.length > 1 ? "<div class=\"sub\">Recommended: lowest fog, smog and blackspot risk for your time.</div>" : "";
        return `<div class="route${r.id === state.selected ? " sel" : ""}" data-route="${r.id}">
          <div class="top"><b>${esc(r.label)}</b><span class="tags">${tags}</span></div>
          <div class="sub"><b class="lvl-${lvl}" style="text-transform:capitalize">${lvl} risk</b> · ${r.distance_km} km · ${Math.floor(r.duration_min / 60)} h ${r.duration_min % 60} min ·
            ${r.summary.levels.severe + r.summary.levels.high} high/severe stretch${r.summary.levels.severe + r.summary.levels.high === 1 ? "" : "es"} · ${r.blackspots_on_route} blackspot${r.blackspots_on_route === 1 ? "" : "s"}</div>${why}
        </div>`;
      }).join("");
    document.querySelectorAll("#routes .route").forEach((el) => { el.onclick = () => selectRoute(el.dataset.route); });
  }

  function viewFor(trip, r) {
    return {
      route: { direction: "forward", direction_label: `${trip.from.name} to ${trip.to.name}, ${r.label}`,
        start: [trip.from.lat, trip.from.lon, trip.from.name], end: [trip.to.lat, trip.to.lon, trip.to.name] },
      request: { depart: trip.request.depart, speed_kmh: r.avg_speed_kmh, scenario: trip.request.scenario },
      data: trip.data, summary: r.summary, best_departure: r.best_departure, segments: r.segments,
      alerts: r.alerts, blackspots: trip.blackspots,
      others: trip.routes.filter((o) => o.id !== r.id).map((o) => ({ id: o.id, label: o.label, path: o.path })),
    };
  }

  function selectRoute(id) {
    if (!state.trip) return;
    stopDrive();
    const r = state.trip.routes.find((x) => x.id === id) || state.trip.routes[0];
    state.selected = r.id;
    const view = viewFor(state.trip, r);
    state.data = view;
    drawRoutes(state.trip);
    drawBadge(view); drawSummary(view); drawDepartures(view); drawStretches(view);
    try { drawMap(view); } catch (err) { console.error("map draw failed", err); }
  }

  // ---------- drive simulation with spoken alerts ----------
  function hav(a, b) {
    const R = 6371, r = Math.PI / 180;
    const dLa = (b[0] - a[0]) * r, dLo = (b[1] - a[1]) * r;
    const x = Math.sin(dLa / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dLo / 2) ** 2;
    return 2 * R * Math.asin(Math.sqrt(x));
  }

  function travelPath(data) {
    const pts = [];
    const rev = data.route.direction === "agra_to_delhi";
    data.segments.forEach((s) => {
      const p = rev ? s.path.slice().reverse() : s.path;
      p.forEach((q) => { if (!pts.length || pts[pts.length - 1][0] !== q[0] || pts[pts.length - 1][1] !== q[1]) pts.push(q); });
    });
    const cum = [0];
    for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + hav(pts[i - 1], pts[i]));
    return { pts, cum, total: cum[cum.length - 1] };
  }

  function pointAt(tp, km) {
    for (let i = 1; i < tp.pts.length; i++) {
      if (km <= tp.cum[i]) {
        const t = (km - tp.cum[i - 1]) / (tp.cum[i] - tp.cum[i - 1] || 1);
        const a = tp.pts[i - 1], b = tp.pts[i];
        return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
      }
    }
    return tp.pts[tp.pts.length - 1];
  }

  function alertGroups(data) {
    // merge back-to-back high/severe stretches of the SAME level into one warning
    const groups = [];
    data.segments.forEach((s) => {
      if (s.risk.level !== "high" && s.risk.level !== "severe") return;
      const last = groups[groups.length - 1];
      if (last && last.level === s.risk.level && Math.abs(last.to_km - s.from_start_km) < 0.5) {
        last.to_km = s.to_km; last.segs.push(s);
      } else groups.push({ level: s.risk.level, from_km: s.from_start_km, to_km: s.to_km, segs: [s] });
    });
    return groups.map((g) => {
      const worst = g.segs.reduce((a, b) => (b.risk.score > a.risk.score ? b : a));
      const minSpeed = Math.min(...g.segs.map((x) => x.safe_speed_kmh));
      const minVis = Math.min(...g.segs.map((x) => x.inputs.effective_visibility_m ?? 99999));
      const len = Math.max(1, Math.round(g.to_km - g.from_km));
      const what = minVis < 1000 ? `fog, visibility down to about ${minVis} metres` : "heavy smog";
      const spot = g.segs.some((x) => x.blackspots.length) ? ", near a known crash spot" : "";
      const ahead = g.from_km < 0.5 ? "Right from the start" : "In 3 kilometres";
      const spoken = `${ahead}: ${g.level} risk ${worst.name}, for ${len} kilometres. ` +
        `${what}${spot}. Slow to ${minSpeed} kilometres per hour.`;
      return { warn_km: Math.max(0, g.from_km - 3), end_km: g.to_km, level: g.level, spoken,
        text: `⚠ ${g.from_km < 0.5 ? "Now" : "In 3 km"}: ${g.level.toUpperCase()} risk ${worst.name} for ${len} km. ` +
          `${what[0].toUpperCase() + what.slice(1)}${spot}. Slow to ${minSpeed} km/h.` };
    });
  }

  function speak(text) {
    if (!$("voice").checked || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "en-IN"; u.rate = 1.05;
    window.speechSynthesis.speak(u);
  }

  function banner(cls, text) {
    const b = $("alertBanner");
    b.className = "alert " + cls;
    b.textContent = text;
  }

  function stopDrive() {
    clearInterval(state.timer); state.timer = null;
    $("driveBtn").textContent = "▶ Simulate the drive";
    if (state.car && state.map) state.map.removeLayer(state.car);
    state.car = null;
  }

  function startDrive() {
    const data = state.data;
    if (!data) return;
    if (state.timer) { stopDrive(); $("alertBanner").classList.add("hidden"); return; }
    const tp = travelPath(data);
    const groups = alertGroups(data);
    const fired = new Set(), cleared = new Set();
    let km = 0, pause = 0;
    $("driveBtn").textContent = "■ Stop";
    if (state.map) {
      state.car = L.marker(tp.pts[0], { icon: L.divIcon({ className: "car", html: "🚗", iconSize: [24, 24], iconAnchor: [12, 12] }) }).addTo(state.map);
    }
    banner("clear", groups.length ? `Drive started. ${groups.length} risky zone${groups.length > 1 ? "s" : ""} ahead.` : "Drive started. No high-risk zones on this trip.");
    state.timer = setInterval(() => {
      if (pause > 0) { pause -= 1; return; }   // hold briefly so each alert can be heard
      km = Math.min(tp.total, km + 0.35);
      const p = pointAt(tp, km);
      if (state.car) state.car.setLatLng(p);
      const spd = data.request.speed_kmh;
      $("driveInfo").textContent = `km ${km.toFixed(0)} of ${tp.total.toFixed(0)} · ${fmtTime(data.request.depart + (km / spd) * 3600)}`;
      groups.forEach((g, i) => {
        if (km >= g.warn_km && !fired.has(i)) {
          fired.add(i); banner(g.level, g.text); speak(g.spoken); pause = 55;
          if (navigator.vibrate) navigator.vibrate([300, 150, 300]);
        }
        if (km >= g.end_km && fired.has(i) && !cleared.has(i)) {
          cleared.add(i);
          const next = groups[i + 1];
          if (!next || next.warn_km > km + 0.5) banner("clear", "✓ Out of the risky zone.");
        }
      });
      if (km >= tp.total) {
        banner("clear", "✓ Arrived. Drive simulation finished.");
        speak("You have arrived.");
        stopDrive();
      }
    }, 60);
  }

  // ---------- load ----------
  async function load() {
    stopDrive();
    $("alertBanner").classList.add("hidden");
    $("go").disabled = true; $("go").textContent = "Checking…";
    const depart = fromInputValue($("depart").value);
    const label = state.mode === "trip" ? "Compare routes" : "Check my route";
    try {
      if (state.mode === "trip") {
        const qs = new URLSearchParams({ from: $("from").value, to: $("to").value, depart, scenario: state.scenario });
        const res = await fetch(`${API}/api/trip?${qs}`);
        const body = await res.json().catch(() => ({}));
        if (!res.ok) {
          if (body.error) { $("summary").innerHTML = `<h3>${esc(body.error)}</h3>`; return; }
          throw new Error("server said " + res.status);
        }
        state.trip = body;
        selectRoute(body.recommended);
      } else {
        const qs = new URLSearchParams({ direction: $("direction").value, depart, speed: $("speed").value, scenario: state.scenario });
        const res = await fetch(`${API}/api/route?${qs}`);
        if (!res.ok) throw new Error("server said " + res.status);
        const data = await res.json();
        state.data = data;
        drawBadge(data); drawSummary(data); drawDepartures(data); drawStretches(data);
        try { drawMap(data); } catch (err) { console.error("map draw failed", err); }
      }
    } catch (e) {
      $("summary").innerHTML = `<h3>Couldn't reach the risk service</h3><p class="hint">${esc(e.message)}. Check that the backend is running and config.js points to it.</p>`;
    } finally {
      $("go").disabled = false; $("go").textContent = label;
    }
  }

  function init() {
    $("depart").value = toInputValue(Math.floor(Date.now() / 1000));
    $("speed").oninput = () => { $("speedOut").textContent = $("speed").value; };
    document.querySelectorAll(".seg-toggle button").forEach((b) => {
      b.onclick = () => {
        document.querySelectorAll(".seg-toggle button").forEach((x) => x.classList.remove("on"));
        b.classList.add("on"); state.scenario = b.dataset.scenario;
        if (state.scenario === "demo") {
          // jump to the foggiest part of the demo night: next 5:00 AM IST
          const now = Date.now() / 1000;
          const istNow = new Date((now * 1000) + IST_MS);
          let t = Date.UTC(istNow.getUTCFullYear(), istNow.getUTCMonth(), istNow.getUTCDate(), 5, 0) / 1000 - IST_MS / 1000;
          if (t < now) t += 86400;
          $("depart").value = toInputValue(t);
        }
        load();
      };
    });
    $("go").onclick = load;
    $("cities").innerHTML = CITY_NAMES.map((c) => `<option value="${c}">`).join("");
    ["from", "to"].forEach((id) => $(id).addEventListener("keydown", (e) => { if (e.key === "Enter") load(); }));
    document.querySelectorAll(".tabs button").forEach((b) => {
      b.onclick = () => {
        document.querySelectorAll(".tabs button").forEach((x) => x.classList.remove("on"));
        b.classList.add("on"); state.mode = b.dataset.mode;
        document.querySelectorAll(".trip-only").forEach((el) => el.classList.toggle("hidden", state.mode !== "trip"));
        document.querySelectorAll(".corridor-only").forEach((el) => el.classList.toggle("hidden", state.mode === "trip"));
        $("go").textContent = state.mode === "trip" ? "Compare routes" : "Check my route";
        load();
      };
    });
    $("direction").onchange = load;
    $("driveBtn").onclick = startDrive;
    initMap();
    load();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
