// Live Bus Map (Zomato/Swiggy/Google Maps style): interactive route map, moving Bus icon, and Clear/Traffic indicator.
// Used by Home Page modal, Admin Live Map tab, and Passenger Track Live view.

let liveMapPollTimer = null;
let liveMapSession = 0;

function stopLiveMapPolling() {
    liveMapSession += 1;
    if (liveMapPollTimer) {
        clearTimeout(liveMapPollTimer);
        liveMapPollTimer = null;
    }
}

function getTrafficMeta(status) {
    if (status === "heavy") {
        return { label: "HEAVY TRAFFIC / DELAY", cls: "traffic-heavy", color: "#B42318", badge: "🚨" };
    }
    if (status === "moderate") {
        return { label: "MODERATE TRAFFIC · SLOW", cls: "traffic-moderate", color: "#D97706", badge: "⚠️" };
    }
    return { label: "LINE CLEAR · SMOOTH ROAD", cls: "traffic-clear", color: "#067647", badge: "✅" };
}

async function renderLiveMapView(stage, currentUser, preferredTripId = null) {
    stopLiveMapPolling();
    const mySession = liveMapSession;
    stage.innerHTML = `<div class="card">Loading trips for Live Map...</div>`;

    let trips = [];
    let prefetchedLive = null;
    try {
        if (preferredTripId) {
            const [tripsRes, liveRes] = await Promise.all([
                apiRequest("/api/v1/trips"),
                apiRequest(`/api/v1/trips/${Number(preferredTripId)}/live`),
            ]);
            if (mySession !== liveMapSession || !stage.isConnected) return;
            trips = (tripsRes.items || []).filter((t) => t.status !== "cancelled");
            prefetchedLive = liveRes;
        } else {
            const res = await apiRequest("/api/v1/trips");
            if (mySession !== liveMapSession || !stage.isConnected) return;
            trips = (res.items || []).filter((t) => t.status !== "cancelled");
        }
    } catch (err) {
        if (mySession === liveMapSession && stage.isConnected) {
            stage.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
        }
        return;
    }

    if (!trips.length) {
        stage.innerHTML = `<div class="card"><div class="empty-box">No active or scheduled trips available to track yet.</div></div>`;
        return;
    }

    const activeId = preferredTripId && trips.some((t) => t.id === Number(preferredTripId))
        ? Number(preferredTripId)
        : trips[0].id;
    const isStaffOrAdmin = Boolean(currentUser && ["admin", "driver", "conductor"].includes(currentUser.role));

    const tripOpts = trips
        .map(
            (t) => `<option value="${t.id}" ${t.id === activeId ? "selected" : ""}>
                #${t.id} · ${escapeHtml(t.route_no)} (${escapeHtml(t.registration_no)}) — ${formatIst(t.departure_time)}${t.conductor_name ? ` · ${escapeHtml(t.conductor_name)}` : ""}
            </option>`,
        )
        .join("");

    stage.innerHTML = `
        <div class="card">
            <div class="card-head">
                <h3>🗺️ Live Bus Tracking &amp; Traffic Status</h3>
                <button type="button" id="lm-refresh-btn" class="btn btn-outline btn-sm">Refresh Now</button>
            </div>
            <div class="toolbar">
                <div style="flex:1; min-width:260px;">
                    <label for="lm-trip-select">Select Bus / Trip</label>
                    <select id="lm-trip-select">${tripOpts}</select>
                </div>
            </div>
            <div id="lm-traffic-banner"></div>
            <div class="live-map-layout">
                <div>
                    <div id="lm-map-box" class="live-map-box">Loading map...</div>
                </div>
                <div class="live-side">
                    <div id="lm-stats-box"></div>
                    <div id="lm-stops-timeline"></div>
                </div>
            </div>
            ${isStaffOrAdmin ? `
            <div class="card" style="margin-top:16px; margin-bottom:0; background:#F8FAFC;">
                <div class="card-head" style="margin-bottom:10px;">
                    <h3>🚌 Driver / Admin Live Route &amp; Traffic Control</h3>
                    <small style="color:var(--muted);">Moves bus icon live &amp; updates Clear/Traffic state for all viewers</small>
                </div>
                <div id="lm-ctrl-msg"></div>
                <div class="toolbar" style="margin-bottom:0;">
                    <div>
                        <label for="lm-traffic-set">Road Status</label>
                        <select id="lm-traffic-set">
                            <option value="clear">Line Clear (Green)</option>
                            <option value="moderate">Moderate Traffic (Amber)</option>
                            <option value="heavy">Heavy Traffic (Red)</option>
                        </select>
                    </div>
                    <div style="flex:1; min-width:200px;">
                        <label for="lm-traffic-note">Road / Traffic Note (optional)</label>
                        <input id="lm-traffic-note" type="text" maxlength="150" placeholder="e.g. Line is clear near Kufri">
                    </div>
                    <button type="button" id="lm-move-btn" class="btn btn-primary">Move Bus to Next Stop 🚌</button>
                    <button type="button" id="lm-update-traffic-btn" class="btn btn-secondary">Update Road Status</button>
                </div>
            </div>` : ""}
        </div>
    `;

    let leafletMap = null;
    let routeLine = null;
    let busMarker = null;
    let stopMarkers = [];

    function drawMap(data) {
        if (mySession !== liveMapSession || !stage.isConnected || !document.getElementById("lm-map-box")) return;
        const { trip, live, stops } = data;
        const tMeta = getTrafficMeta(live.traffic_status);

        document.getElementById("lm-traffic-banner").innerHTML = `
            <div class="traffic-banner ${tMeta.cls}">
                <div>
                    <strong>${tMeta.badge} ${tMeta.label}</strong>
                    <div style="font-size:13px; margin-top:2px;">${escapeHtml(live.traffic_note)}</div>
                </div>
                <div style="text-align:right; font-size:13px;">
                    <div><strong>Speed:</strong> ${live.speed_kmh} km/h</div>
                    <div><strong>Next Stop:</strong> ${escapeHtml(live.next_stop_name)} (${live.eta_minutes} min ETA)</div>
                </div>
            </div>
        `;

        document.getElementById("lm-stats-box").innerHTML = `
            <div class="kpi-card" style="margin-bottom:12px;">
                <div class="kpi-label">${escapeHtml(trip.route_no)} · ${escapeHtml(trip.registration_no)}</div>
                <div class="kpi-value" style="font-size:18px;">🚌 At ${escapeHtml(live.current_stop_name)}</div>
                <div class="kpi-sub">Conductor: ${escapeHtml(trip.conductor_name || "Unassigned")} · Updated: ${formatIst(live.updated_at)}</div>
            </div>
        `;

        document.getElementById("lm-stops-timeline").innerHTML = `
            <div class="timeline-card">
                <strong style="color:var(--aubergine); display:block; margin-bottom:8px;">Route Stops (${stops.length})</strong>
                ${stops.map((s) => {
                    const done = s.seq < live.current_stop_seq;
                    const here = s.seq === live.current_stop_seq;
                    return `<div class="tl-item ${here ? "tl-here" : done ? "tl-done" : ""}">
                        <span class="tl-dot">${here ? "🚌" : done ? "✓" : s.seq}</span>
                        <div>
                            <strong>${escapeHtml(s.name)}</strong>
                            <small style="display:block; color:var(--muted);">${s.minutes_from_origin} mins · ${s.distance_km} km</small>
                        </div>
                    </div>`;
                }).join("")}
            </div>
        `;

        const mapBox = document.getElementById("lm-map-box");
        if (!window.L) {
            mapBox.innerHTML = `<div class="empty-box">Map tiles offline — live route progress &amp; traffic status shown alongside.</div>`;
            return;
        }

        if (!leafletMap) {
            mapBox.innerHTML = "";
            leafletMap = window.L.map(mapBox).setView([live.lat, live.lng], 12);
            window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
                maxZoom: 18,
                attribution: "&copy; OpenStreetMap",
            }).addTo(leafletMap);
        }

        if (routeLine) leafletMap.removeLayer(routeLine);
        stopMarkers.forEach((m) => leafletMap.removeLayer(m));
        stopMarkers = [];

        const coords = stops.map((s) => [s.lat, s.lng]);
        if (coords.length >= 2) {
            routeLine = window.L.polyline(coords, { color: tMeta.color, weight: 6, opacity: 0.85 }).addTo(leafletMap);
            if (!busMarker) {
                leafletMap.fitBounds(routeLine.getBounds(), { padding: [30, 30] });
            }
        }

        stops.forEach((s) => {
            const marker = window.L.circleMarker([s.lat, s.lng], {
                radius: 6,
                color: "#3A0F34",
                weight: 2,
                fillColor: s.seq <= live.current_stop_seq ? "#EAA000" : "#FFFFFF",
                fillOpacity: 1,
            }).bindPopup(`<strong>${s.seq}. ${escapeHtml(s.name)}</strong><br>${escapeHtml(s.landmark || "")}`);
            marker.addTo(leafletMap);
            stopMarkers.push(marker);
        });

        const busIcon = window.L.divIcon({
            className: "bus-map-pin-wrap",
            html: `<div class="bus-map-pin">🚌 ${escapeHtml(trip.route_no)}</div>`,
            iconSize: [86, 32],
            iconAnchor: [43, 16],
        });
        if (!busMarker) {
            busMarker = window.L.marker([live.lat, live.lng], { icon: busIcon, zIndexOffset: 500 }).addTo(leafletMap);
        } else {
            busMarker.setLatLng([live.lat, live.lng]);
            busMarker.setIcon(busIcon);
            leafletMap.panTo([live.lat, live.lng], { animate: true });
        }
        busMarker.bindPopup(
            `<strong>🚌 ${escapeHtml(trip.bus_name)} (${escapeHtml(trip.registration_no)})</strong><br>${tMeta.badge} ${tMeta.label}<br>Speed: ${live.speed_kmh} km/h · Next: ${escapeHtml(live.next_stop_name)}`,
        );
    }

    function scheduleNextPoll() {
        if (liveMapPollTimer) clearTimeout(liveMapPollTimer);
        if (mySession === liveMapSession && stage.isConnected) {
            liveMapPollTimer = setTimeout(loadLive, 8000);
        }
    }

    async function loadLive() {
        if (mySession !== liveMapSession || !stage.isConnected || !document.getElementById("lm-map-box")) {
            return;
        }
        const tripId = Number(document.getElementById("lm-trip-select")?.value || activeId);
        try {
            const data = await apiRequest(`/api/v1/trips/${tripId}/live`);
            if (mySession !== liveMapSession || !stage.isConnected || !document.getElementById("lm-map-box")) {
                return;
            }
            drawMap(data);
        } catch (err) {
            const banner = document.getElementById("lm-traffic-banner");
            if (mySession === liveMapSession && banner) {
                banner.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
            }
        }
        scheduleNextPoll();
    }

    async function sendStep(stay) {
        if (mySession !== liveMapSession || !stage.isConnected) return;
        const tripId = Number(document.getElementById("lm-trip-select")?.value || activeId);
        const msgBox = document.getElementById("lm-ctrl-msg");
        if (msgBox) msgBox.innerHTML = "";
        try {
            const updated = await apiRequest(`/api/v1/trips/${tripId}/simulate-step`, {
                method: "POST",
                body: {
                    stay,
                    traffic_status: document.getElementById("lm-traffic-set").value,
                    traffic_note: document.getElementById("lm-traffic-note").value.trim() || null,
                },
            });
            if (mySession === liveMapSession && stage.isConnected && document.getElementById("lm-map-box")) {
                drawMap(updated);
            }
        } catch (err) {
            if (mySession === liveMapSession && msgBox) {
                msgBox.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
            }
        }
    }

    const tripSelect = document.getElementById("lm-trip-select");
    const refreshBtn = document.getElementById("lm-refresh-btn");
    if (!tripSelect || !refreshBtn || mySession !== liveMapSession || !stage.isConnected) return;

    tripSelect.onchange = () => {
        busMarker = null;
        loadLive();
    };
    refreshBtn.onclick = loadLive;
    if (isStaffOrAdmin) {
        document.getElementById("lm-move-btn").onclick = () => sendStep(false);
        document.getElementById("lm-update-traffic-btn").onclick = () => sendStep(true);
    }

    if (prefetchedLive && prefetchedLive.trip?.id === activeId) {
        drawMap(prefetchedLive);
        scheduleNextPoll();
    } else {
        await loadLive();
    }
}

function openLiveMapModal(tripId, currentUser) {
    showModal("🗺️ Live Bus Map & Traffic", `<div id="modal-live-map-host"></div>`, null, true);
    renderLiveMapView(document.getElementById("modal-live-map-host"), currentUser, tripId);
}
