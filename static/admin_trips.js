// Admin Dashboard and Trips screens (assign at runtime, update/reassign, and status updates).
// Used by static/app.js when the signed-in user has role === "admin".

async function renderAdminDashboard(stage, currentUser, savedTripNotice = null) {
    stage.innerHTML = `<div class="card">Loading live TransitOS dashboard...</div>`;
    try {
        const today = todayIstDate();
        const [summary, tripsData] = await Promise.all([
            apiRequest("/api/v1/admin/dashboard"),
            apiRequest(`/api/v1/trips?date_from=${encodeURIComponent(today)}`),
        ]);
        if (typeof activeTabKey !== "undefined" && activeTabKey !== "dashboard") return;

        const trips = tripsData.items || [];
        const todayTripsCount = trips.filter((t) => t.trip_date === today).length;
        const conductorsCount = summary.users_by_role?.conductor || 0;
        const activeBuses = summary.buses_by_status?.active || 0;
        const noticeHtml = savedTripNotice
            ? `<div class="alert alert-ok">✅ Trip <strong>#${savedTripNotice.id}</strong> saved &amp; scheduled for <strong>${escapeHtml(savedTripNotice.trip_date)}</strong> (${formatIst(savedTripNotice.departure_time)} IST)!</div>`
            : "";

        stage.innerHTML = `
            ${noticeHtml}
            <div class="hero-card">
                <div>
                    <small>Admin Control Center</small>
                    <h3>Welcome, ${escapeHtml(currentUser.full_name)}!</h3>
                    <p>Live overview from TiDB Cloud · Today (${escapeHtml(today)} IST)</p>
                </div>
                <button type="button" id="dash-assign-btn" class="btn btn-primary">+ Assign New Trip</button>
            </div>

            <div class="kpi-grid">
                <div class="kpi-card">
                    <div class="kpi-label">Active Buses</div>
                    <div class="kpi-value">${activeBuses}</div>
                    <div class="kpi-sub">${summary.buses_by_status?.maintenance || 0} in maintenance</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-label">Active Routes &amp; Stops</div>
                    <div class="kpi-value">${summary.active_routes}</div>
                    <div class="kpi-sub">${summary.active_stops} active stops</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-label">Conductors in DB</div>
                    <div class="kpi-value">${conductorsCount}</div>
                    <div class="kpi-sub">${summary.users_by_role?.driver || 0} drivers · ${todayTripsCount} today · ${trips.length} upcoming</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-label">Ticket Bookings</div>
                    <div class="kpi-value">${summary.active_bookings}</div>
                    <div class="kpi-sub">Revenue: ${formatRupees(summary.revenue_paise)}</div>
                </div>
            </div>

            <div class="card">
                <div class="card-head">
                    <h3>Today &amp; Upcoming Trips (${trips.length})</h3>
                    <button type="button" id="dash-view-trips-btn" class="btn btn-outline btn-sm">Open All Trips</button>
                </div>
                <div id="dash-trips-wrap"></div>
            </div>
        `;

        renderTripsTable(document.getElementById("dash-trips-wrap"), trips, (saved) => renderAdminDashboard(stage, currentUser, saved));
        document.getElementById("dash-assign-btn").onclick = () => openTripModal(null, (saved) => renderAdminDashboard(stage, currentUser, saved));
        document.getElementById("dash-view-trips-btn").onclick = () => switchView("trips");
    } catch (err) {
        if (typeof activeTabKey !== "undefined" && activeTabKey !== "dashboard") return;
        stage.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
    }
}

async function renderAdminTrips(stage) {
    stage.innerHTML = `<div class="card">Loading trips and conductors...</div>`;
    let conductors = [];
    try {
        const res = await apiRequest("/api/v1/admin/users?role=conductor");
        conductors = res.items || [];
    } catch (err) {
        if (typeof activeTabKey !== "undefined" && activeTabKey !== "trips") return;
        stage.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
        return;
    }
    if (typeof activeTabKey !== "undefined" && activeTabKey !== "trips") return;

    const conductorOptions = conductors
        .map((c) => `<option value="${c.id}">${escapeHtml(c.full_name)} (${escapeHtml(c.email)})</option>`)
        .join("");

    stage.innerHTML = `
        <div class="card">
            <div class="card-head">
                <h3>Trips &amp; Conductor Assignments</h3>
                <button type="button" id="new-trip-btn" class="btn btn-primary">+ Assign New Trip</button>
            </div>
            <div id="trips-save-msg"></div>
            <div class="toolbar">
                <div>
                    <label for="f-trip-date">Date (blank = all dates)</label>
                    <input id="f-trip-date" type="date" value="">
                </div>
                <div style="min-width: 240px;">
                    <label for="f-trip-conductor">Conductor (${conductors.length} loaded)</label>
                    <select id="f-trip-conductor">
                        <option value="">All Conductors</option>
                        ${conductorOptions}
                    </select>
                </div>
                <div>
                    <label for="f-trip-status">Status</label>
                    <select id="f-trip-status">
                        <option value="">All</option>
                        <option value="scheduled">Scheduled</option>
                        <option value="running">Running</option>
                        <option value="completed">Completed</option>
                        <option value="cancelled">Cancelled</option>
                    </select>
                </div>
                <button type="button" id="f-trip-apply" class="btn btn-secondary">Filter</button>
                <button type="button" id="f-trip-all" class="btn btn-outline">Show All Dates</button>
            </div>
            <div id="trips-table-wrap"><div class="empty-box">Loading...</div></div>
        </div>
    `;

    async function loadFilteredTrips(savedTrip = null) {
        const msgEl = document.getElementById("trips-save-msg");
        if (savedTrip && savedTrip.id) {
            // Switch filter to the newly scheduled trip's date so it is immediately shown.
            document.getElementById("f-trip-date").value = savedTrip.trip_date || "";
            document.getElementById("f-trip-conductor").value = "";
            document.getElementById("f-trip-status").value = "";
            msgEl.innerHTML = `<div class="alert alert-ok">✅ Trip <strong>#${savedTrip.id}</strong> saved &amp; scheduled for <strong>${escapeHtml(savedTrip.trip_date)}</strong> (${formatIst(savedTrip.departure_time)} IST)!</div>`;
        }
        const wrap = document.getElementById("trips-table-wrap");
        wrap.innerHTML = `<div class="empty-box">Loading trips...</div>`;
        const qs = new URLSearchParams();
        const dt = document.getElementById("f-trip-date").value;
        const cid = document.getElementById("f-trip-conductor").value;
        const st = document.getElementById("f-trip-status").value;
        if (dt) qs.set("date", dt);
        if (cid) qs.set("conductor_id", cid);
        if (st) qs.set("status", st);
        try {
            const data = await apiRequest(`/api/v1/trips?${qs.toString()}`);
            renderTripsTable(wrap, data.items || [], loadFilteredTrips);
        } catch (err) {
            wrap.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
        }
    }

    document.getElementById("f-trip-apply").onclick = () => loadFilteredTrips();
    document.getElementById("f-trip-all").onclick = () => {
        document.getElementById("f-trip-date").value = "";
        document.getElementById("trips-save-msg").innerHTML = "";
        loadFilteredTrips();
    };
    document.getElementById("new-trip-btn").onclick = () => openTripModal(null, loadFilteredTrips);
    loadFilteredTrips();
}

function renderTripsTable(container, trips, reloadCallback) {
    if (!trips.length) {
        container.innerHTML = `<div class="empty-box">No trips match this filter. Click <strong>+ Assign New Trip</strong> above to schedule one.</div>`;
        return;
    }

    const rowsHtml = trips
        .map(
            (t) => `
            <tr>
                <td>#${t.id}</td>
                <td><strong>${escapeHtml(t.trip_date)}</strong><br><small>${formatIst(t.departure_time)}</small></td>
                <td><strong>${escapeHtml(t.route_no)}</strong><br><small>${escapeHtml(t.route_name)}</small></td>
                <td>${escapeHtml(t.registration_no)}<br><small>${escapeHtml(t.bus_name)}</small></td>
                <td>${t.conductor_name ? escapeHtml(t.conductor_name) : "<em>Unassigned</em>"}</td>
                <td>${t.driver_name ? escapeHtml(t.driver_name) : "<em>Unassigned</em>"}</td>
                <td>${statusBadge(t.status)}${t.delay_min ? `<br><small>+${t.delay_min} min delay</small>` : ""}</td>
                <td>
                    <button type="button" class="btn btn-primary btn-sm edit-trip-btn" data-id="${t.id}">Edit / Reassign</button>
                    <button type="button" class="btn btn-outline btn-sm track-trip-btn" data-id="${t.id}">Map 🚌</button>
                    <button type="button" class="btn btn-outline btn-sm status-trip-btn" data-id="${t.id}">Status</button>
                </td>
            </tr>
        `,
        )
        .join("");

    container.innerHTML = `
        <div class="table-wrap">
            <table>
                <thead>
                    <tr>
                        <th>ID</th><th>Date &amp; IST Time</th><th>Route</th><th>Bus</th>
                        <th>Conductor</th><th>Driver</th><th>Status</th><th>Actions</th>
                    </tr>
                </thead>
                <tbody>${rowsHtml}</tbody>
            </table>
        </div>
    `;

    const byId = Object.fromEntries(trips.map((t) => [String(t.id), t]));
    container.querySelectorAll(".edit-trip-btn").forEach((btn) => {
        btn.onclick = () => openTripModal(byId[btn.dataset.id], reloadCallback);
    });
    container.querySelectorAll(".track-trip-btn").forEach((btn) => {
        btn.onclick = () => openLiveMapModal(Number(btn.dataset.id), { role: "admin" });
    });
    container.querySelectorAll(".status-trip-btn").forEach((btn) => {
        btn.onclick = () => openTripStatusModal(byId[btn.dataset.id], reloadCallback);
    });
}

async function openTripModal(existingTrip, onSaved) {
    showModal(existingTrip ? `Update / Reassign Trip #${existingTrip.id}` : "Assign New Trip", `<p>Loading routes, buses, and conductors...</p>`);
    try {
        const [routesRes, busesRes, condRes, drvRes] = await Promise.all([
            apiRequest("/api/v1/routes"),
            apiRequest("/api/v1/buses?status=active"),
            apiRequest("/api/v1/admin/users?role=conductor"),
            apiRequest("/api/v1/admin/users?role=driver"),
        ]);
        const routes = routesRes.items || [];
        const buses = busesRes.items || [];
        const conductors = condRes.items || [];
        const drivers = drvRes.items || [];

        const routeOpts = routes
            .map((r) => `<option value="${r.id}" ${existingTrip?.route_id === r.id ? "selected" : ""}>${escapeHtml(r.route_no)} — ${escapeHtml(r.name)}</option>`)
            .join("");
        const busOpts = buses
            .map((b) => `<option value="${b.id}" ${existingTrip?.bus_id === b.id ? "selected" : ""}>${escapeHtml(b.registration_no)} — ${escapeHtml(b.name)} (${b.total_seats} seats)</option>`)
            .join("");
        const condOpts = conductors
            .map((c) => `<option value="${c.id}" ${existingTrip?.conductor_id === c.id ? "selected" : ""}>${escapeHtml(c.full_name)} (${escapeHtml(c.email)})</option>`)
            .join("");
        const drvOpts = drivers
            .map((d) => `<option value="${d.id}" ${existingTrip?.driver_id === d.id ? "selected" : ""}>${escapeHtml(d.full_name)} (${escapeHtml(d.email)})</option>`)
            .join("");

        const defaultDate = existingTrip ? existingTrip.trip_date : todayIstDate();
        const defaultTime = existingTrip ? utcToIstTimeInput(existingTrip.departure_time) : "11:00";

        showModal(
            existingTrip ? `Update / Reassign Trip #${existingTrip.id}` : "Assign New Trip",
            `
            <div id="trip-modal-msg"></div>
            <form id="trip-modal-form">
                <div class="form-group">
                    <label for="m-route">Route</label>
                    <select id="m-route" required>${routeOpts}</select>
                </div>
                <div class="form-group">
                    <label for="m-bus">Active Bus</label>
                    <select id="m-bus" required>${busOpts}</select>
                </div>
                <div class="form-grid">
                    <div class="form-group">
                        <label for="m-conductor">Conductor (${conductors.length} from DB)</label>
                        <select id="m-conductor">
                            <option value="">-- Unassigned --</option>
                            ${condOpts}
                        </select>
                    </div>
                    <div class="form-group">
                        <label for="m-driver">Driver (${drivers.length} from DB)</label>
                        <select id="m-driver">
                            <option value="">-- Unassigned --</option>
                            ${drvOpts}
                        </select>
                    </div>
                </div>
                <div class="form-grid">
                    <div class="form-group">
                        <label for="m-date">Trip Date</label>
                        <input id="m-date" type="date" value="${escapeHtml(defaultDate)}" required>
                    </div>
                    <div class="form-group">
                        <label for="m-time">Departure Time (India Time IST)</label>
                        <input id="m-time" type="time" value="${escapeHtml(defaultTime)}" required>
                    </div>
                </div>
                <button type="submit" id="trip-save-btn" class="btn btn-primary" style="width: 100%; justify-content: center;">
                    ${existingTrip ? "Save Updated Trip" : "Create & Assign Trip"}
                </button>
            </form>
            `,
            () => {
                document.getElementById("trip-modal-form").onsubmit = async (event) => {
                    event.preventDefault();
                    const msgBox = document.getElementById("trip-modal-msg");
                    const saveBtn = document.getElementById("trip-save-btn");
                    const defaultLabel = existingTrip ? "Save Updated Trip" : "Create & Assign Trip";
                    msgBox.innerHTML = "";
                    saveBtn.disabled = true;
                    saveBtn.textContent = "Saving Trip...";
                    const payload = {
                        route_id: Number(document.getElementById("m-route").value),
                        bus_id: Number(document.getElementById("m-bus").value),
                        conductor_id: document.getElementById("m-conductor").value ? Number(document.getElementById("m-conductor").value) : null,
                        driver_id: document.getElementById("m-driver").value ? Number(document.getElementById("m-driver").value) : null,
                        trip_date: document.getElementById("m-date").value,
                        departure_time: istToUtcIso(document.getElementById("m-date").value, document.getElementById("m-time").value),
                    };
                    try {
                        const saved = existingTrip
                            ? await apiRequest(`/api/v1/trips/${existingTrip.id}`, { method: "PUT", body: payload })
                            : await apiRequest("/api/v1/trips", { method: "POST", body: payload });
                        closeModal();
                        if (onSaved) onSaved(saved);
                    } catch (err) {
                        saveBtn.disabled = false;
                        saveBtn.textContent = defaultLabel;
                        msgBox.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
                    }
                };
            },
        );
    } catch (err) {
        showModal("Trip Error", `<div class="alert alert-error">${escapeHtml(err.message)}</div>`);
    }
}

function openTripStatusModal(trip, onSaved) {
    const opts = ["scheduled", "running", "completed", "cancelled"]
        .map((st) => `<option value="${st}" ${trip.status === st ? "selected" : ""}>${st}</option>`)
        .join("");

    showModal(
        `Trip #${trip.id} Status & Delay`,
        `
        <div id="status-modal-msg"></div>
        <form id="status-modal-form">
            <div class="form-group">
                <label for="ms-status">Trip Status</label>
                <select id="ms-status">${opts}</select>
            </div>
            <div class="form-group">
                <label for="ms-delay">Delay (minutes, 0-240)</label>
                <input id="ms-delay" type="number" min="0" max="240" value="${Number(trip.delay_min || 0)}">
            </div>
            <div class="form-group">
                <label for="ms-reason">Delay Reason (optional)</label>
                <input id="ms-reason" type="text" maxlength="150" value="${escapeHtml(trip.delay_reason || "")}">
            </div>
            <button type="submit" class="btn btn-primary" style="width: 100%; justify-content: center;">Update Status</button>
        </form>
        `,
        () => {
            document.getElementById("status-modal-form").onsubmit = async (event) => {
                event.preventDefault();
                try {
                    await apiRequest(`/api/v1/trips/${trip.id}/status`, {
                        method: "PATCH",
                        body: {
                            status: document.getElementById("ms-status").value,
                            delay_min: Number(document.getElementById("ms-delay").value),
                            delay_reason: document.getElementById("ms-reason").value.trim() || null,
                        },
                    });
                    closeModal();
                    if (onSaved) onSaved();
                } catch (err) {
                    document.getElementById("status-modal-msg").innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
                }
            };
        },
    );
}
