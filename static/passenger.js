// Passenger & Student screens: Search Buses, Seat Map Booking, My Bookings, and Bus Passes.
// Used by static/app.js when role is "passenger" or "student".

async function renderPassengerSearch(stage, currentUser) {
    stage.innerHTML = `<div class="card">Loading bus stops...</div>`;
    let stops = [];
    try {
        const res = await apiRequest("/api/v1/stops");
        stops = res.items || [];
    } catch (err) {
        stage.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
        return;
    }

    const fromOptions = stops.map((s, idx) => `<option value="${s.id}" ${idx === 0 ? "selected" : ""}>${escapeHtml(s.name)}</option>`).join("");
    const toOptions = stops.map((s, idx) => `<option value="${s.id}" ${idx === Math.min(2, stops.length - 1) ? "selected" : ""}>${escapeHtml(s.name)}</option>`).join("");

    stage.innerHTML = `
        <div class="hero-card">
            <div>
                <small>Passenger &amp; Student Portal</small>
                <h3>Welcome, ${escapeHtml(currentUser.full_name)}!</h3>
                <p>Search live buses, pick your seat, and get instant QR tickets.</p>
            </div>
        </div>
        <div class="card">
            <div class="card-head"><h3>Search Buses</h3></div>
            <form id="search-form" class="toolbar">
                <div style="min-width:170px; flex:1;"><label>From Stop</label><select id="p-from">${fromOptions}</select></div>
                <div style="min-width:170px; flex:1;"><label>To Stop</label><select id="p-to">${toOptions}</select></div>
                <div><label>Date</label><input id="p-date" type="date" value="${todayIstDate()}"></div>
                <div>
                    <label>Sort</label>
                    <select id="p-sort"><option value="time">Earliest Time</option><option value="fare">Lowest Fare</option></select>
                </div>
                <label style="padding-bottom:8px;"><input id="p-ac" type="checkbox"> AC Only</label>
                <button type="submit" class="btn btn-primary">Search Buses</button>
            </form>
            <div id="search-results"><div class="empty-box">Pick stops and date, then click <strong>Search Buses</strong>.</div></div>
        </div>
    `;

    async function runSearch(event) {
        if (event) event.preventDefault();
        const box = document.getElementById("search-results");
        box.innerHTML = `<div class="empty-box">Searching available buses...</div>`;
        const qs = new URLSearchParams({
            from_stop_id: document.getElementById("p-from").value,
            to_stop_id: document.getElementById("p-to").value,
            date: document.getElementById("p-date").value,
            sort: document.getElementById("p-sort").value,
        });
        if (document.getElementById("p-ac").checked) qs.set("has_ac", "true");

        try {
            const res = await apiRequest(`/api/v1/trips/search?${qs.toString()}`);
            const items = res.items || [];
            if (!items.length) {
                box.innerHTML = `<div class="empty-box">No direct buses found for this route and date.</div>`;
                return;
            }
            box.innerHTML = `
                <div class="table-wrap"><table>
                    <thead><tr><th>Departure (IST)</th><th>Route &amp; Bus</th><th>Features</th><th>Duration</th><th>Fare</th><th>Action</th></tr></thead>
                    <tbody>${items.map((item, idx) => `
                        <tr>
                            <td><strong>${formatIst(item.departure_time)}</strong>${item.delay_min ? `<br><small>+${item.delay_min}m delay</small>` : ""}</td>
                            <td><strong>${escapeHtml(item.route_no)}</strong> · ${escapeHtml(item.bus_name)}<br><small>${escapeHtml(item.registration_no)} (${escapeHtml(item.bus_type)})</small></td>
                            <td>${item.has_ac ? "AC " : "Non-AC "}${item.has_wifi ? "· WiFi " : ""}${item.has_charging ? "· USB" : ""}</td>
                            <td>${item.travel_minutes} mins</td>
                            <td><strong>${formatRupees(item.fare_paise)}</strong></td>
                            <td>
                                <button type="button" class="btn btn-primary btn-sm pick-seat-btn" data-idx="${idx}">Select Seat</button>
                                <button type="button" class="btn btn-outline btn-sm map-trip-btn" data-id="${item.trip_id}">Track 🚌</button>
                            </td>
                        </tr>`).join("")}</tbody>
                </table></div>`;
            box.querySelectorAll(".pick-seat-btn").forEach((btn) => {
                btn.onclick = () => openSeatBookingModal(items[Number(btn.dataset.idx)], currentUser, () => runSearch());
            });
            box.querySelectorAll(".map-trip-btn").forEach((btn) => {
                btn.onclick = () => openLiveMapModal(Number(btn.dataset.id), currentUser);
            });
        } catch (err) {
            box.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
        }
    }

    document.getElementById("search-form").onsubmit = runSearch;
    runSearch();
}

async function openSeatBookingModal(tripItem, currentUser, onBooked) {
    showModal(`Select Seat · ${tripItem.bus_name}`, `<p>Loading seat map...</p>`);
    try {
        const seatData = await apiRequest(`/api/v1/trips/${tripItem.trip_id}/seats?from_seq=${tripItem.from_seq}&to_seq=${tripItem.to_seq}`);
        let selectedSeat = null;

        const seatsHtml = seatData.seats
            .map((s) => {
                const cls = s.status === "occupied" ? "occupied" : s.women_only ? "women" : "";
                return `<button type="button" class="seat-btn ${cls}" data-seat="${s.seat_no}" ${s.status === "occupied" ? "disabled" : ""}>${s.seat_no}${s.women_only ? "W" : ""}</button>`;
            })
            .join("");

        showModal(
            `Book Seat · ${tripItem.route_no} (${formatRupees(seatData.fare_paise)})`,
            `
            <p style="font-size:13px; color:var(--muted); margin-bottom:8px;">Seats marked <strong>W</strong> (1–4) are reserved for female passengers. Dashed seats are already booked.</p>
            <div class="seat-grid">${seatsHtml}</div>
            <div id="bk-msg"></div>
            <form id="bk-form">
                <div class="form-grid">
                    <div class="form-group"><label>Passenger Name</label><input id="bk-name" type="text" required value="${escapeHtml(currentUser.full_name)}"></div>
                    <div class="form-group"><label>Gender</label>
                        <select id="bk-gender">
                            <option value="female">Female</option>
                            <option value="male">Male</option>
                            <option value="other">Other</option>
                        </select>
                    </div>
                </div>
                <button type="submit" id="bk-submit" class="btn btn-primary" style="width:100%; justify-content:center;">Confirm Booking (${formatRupees(seatData.fare_paise)})</button>
            </form>
            `,
            (bodyEl) => {
                bodyEl.querySelectorAll(".seat-btn:not([disabled])").forEach((btn) => {
                    btn.onclick = () => {
                        bodyEl.querySelectorAll(".seat-btn").forEach((b) => b.classList.remove("selected"));
                        btn.classList.add("selected");
                        selectedSeat = Number(btn.dataset.seat);
                    };
                });
                document.getElementById("bk-form").onsubmit = async (event) => {
                    event.preventDefault();
                    const msgBox = document.getElementById("bk-msg");
                    if (!selectedSeat) {
                        msgBox.innerHTML = `<div class="alert alert-error">Please click an available seat first.</div>`;
                        return;
                    }
                    const reqId = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now());
                    try {
                        const created = await apiRequest("/api/v1/bookings", {
                            method: "POST",
                            body: {
                                trip_id: tripItem.trip_id,
                                seat_no: selectedSeat,
                                from_seq: tripItem.from_seq,
                                to_seq: tripItem.to_seq,
                                passenger_name: document.getElementById("bk-name").value.trim(),
                                passenger_gender: document.getElementById("bk-gender").value,
                                request_id: reqId,
                            },
                        });
                        const qr = await apiRequest(`/api/v1/bookings/${created.id}/qr`);
                        showModal(
                            "Ticket Confirmed!",
                            `<div class="alert alert-ok">Booking <strong>${escapeHtml(created.booking_code)}</strong> confirmed · Seat #${created.seat_no} · ${formatRupees(created.fare_paise)}</div>
                             <label>Show this Ticket QR to Conductor:</label>
                             <div class="qr-box">${escapeHtml(qr.qr_text)}</div>
                             <div style="display:flex; gap:8px;">
                                 <button type="button" class="btn btn-primary" onclick="window.print()">Print / Save PDF</button>
                                 <button type="button" class="btn btn-secondary" onclick="closeModal()">Done</button>
                             </div>`,
                        );
                        if (onBooked) onBooked();
                    } catch (err) {
                        msgBox.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
                    }
                };
            },
        );
    } catch (err) {
        showModal("Seat Map Error", `<div class="alert alert-error">${escapeHtml(err.message)}</div>`);
    }
}

async function renderPassengerBookings(stage) {
    stage.innerHTML = `<div class="card">Loading your bookings...</div>`;
    try {
        const res = await apiRequest("/api/v1/bookings");
        const items = res.items || [];
        stage.innerHTML = `
            <div class="card">
                <div class="card-head"><h3>My Ticket Bookings (${items.length})</h3></div>
                <div class="table-wrap"><table>
                    <thead><tr><th>Code</th><th>Trip</th><th>Seat</th><th>Passenger</th><th>Fare</th><th>Status</th><th>Actions</th></tr></thead>
                    <tbody>${items.map((b) => `
                        <tr>
                            <td><strong>${escapeHtml(b.booking_code)}</strong><br><small>${formatIst(b.created_at)}</small></td>
                            <td>Trip #${b.trip_id} (Stops ${b.from_seq}→${b.to_seq})</td>
                            <td>#${b.seat_no}</td>
                            <td>${escapeHtml(b.passenger_name)}</td>
                            <td>${formatRupees(b.fare_paise)}</td>
                            <td>${statusBadge(b.status)}</td>
                            <td>
                                ${b.status === "confirmed" || b.status === "boarded" ? `<button type="button" class="btn btn-primary btn-sm bk-qr-btn" data-id="${b.id}">QR Ticket</button>` : ""}
                                <button type="button" class="btn btn-outline btn-sm bk-map-btn" data-trip="${b.trip_id}">Track 🚌</button>
                                ${b.status === "confirmed" ? `<button type="button" class="btn btn-danger btn-sm bk-can-btn" data-id="${b.id}">Cancel</button>` : ""}
                            </td>
                        </tr>`).join("") || `<tr><td colspan="7" class="empty-box">No bookings yet. Search a bus to book your first ticket!</td></tr>`}</tbody>
                </table></div>
            </div>`;
        stage.querySelectorAll(".bk-map-btn").forEach((btn) => {
            btn.onclick = () => openLiveMapModal(Number(btn.dataset.trip), { role: "passenger" });
        });
        stage.querySelectorAll(".bk-qr-btn").forEach((btn) => {
            btn.onclick = async () => {
                try {
                    const qr = await apiRequest(`/api/v1/bookings/${btn.dataset.id}/qr`);
                    showModal(`Ticket QR · ${qr.booking_code}`, `<div class="qr-box">${escapeHtml(qr.qr_text)}</div>`);
                } catch (err) {
                    window.alert(err.message);
                }
            };
        });
        stage.querySelectorAll(".bk-can-btn").forEach((btn) => {
            btn.onclick = async () => {
                if (!window.confirm("Cancel this booking and free the seat?")) return;
                try {
                    await apiRequest(`/api/v1/bookings/${btn.dataset.id}/cancel`, { method: "POST" });
                    renderPassengerBookings(stage);
                } catch (err) {
                    window.alert(err.message);
                }
            };
        });
    } catch (err) {
        stage.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
    }
}

async function renderPassengerPasses(stage) {
    stage.innerHTML = `<div class="card">Loading bus passes...</div>`;
    try {
        const [routesRes, appsRes, passesRes] = await Promise.all([
            apiRequest("/api/v1/routes"),
            apiRequest("/api/v1/passes/applications"),
            apiRequest("/api/v1/passes"),
        ]);
        const routeOpts = (routesRes.items || []).map((r) => `<option value="${r.id}">${escapeHtml(r.route_no)} — ${escapeHtml(r.name)}</option>`).join("");
        const apps = appsRes.applications || [];
        const passes = passesRes.passes || [];

        stage.innerHTML = `
            <div class="card">
                <div class="card-head"><h3>Apply for a Bus Pass</h3></div>
                <div id="pass-apply-msg"></div>
                <form id="pass-apply-form" class="form-grid">
                    <div><label>Pass Type</label>
                        <select id="pa-type">
                            <option value="monthly">Monthly Pass (30 days)</option>
                            <option value="quarterly">Quarterly Pass (90 days)</option>
                            <option value="college_pass">College Student Pass (180 days)</option>
                            <option value="green_card">Green Card (365 days)</option>
                        </select>
                    </div>
                    <div><label>Route (optional)</label><select id="pa-route"><option value="">All Routes</option>${routeOpts}</select></div>
                    <div><label>College / Institution (required for College Pass)</label><input id="pa-inst" type="text" placeholder="e.g. HPU Shimla"></div>
                    <div><label>Student / ID Number</label><input id="pa-idno" type="text" placeholder="e.g. BCA-2026-01"></div>
                    <div style="display:flex; align-items:flex-end;"><button type="submit" class="btn btn-primary" style="width:100%; justify-content:center;">Submit Application</button></div>
                </form>
            </div>
            <div class="card">
                <div class="card-head"><h3>My Active &amp; Issued Passes (${passes.length})</h3></div>
                <div class="table-wrap"><table>
                    <thead><tr><th>Code</th><th>Type</th><th>Valid Dates</th><th>Status</th><th>Daily QR</th></tr></thead>
                    <tbody>${passes.map((p) => `
                        <tr>
                            <td><strong>${escapeHtml(p.pass_code)}</strong></td>
                            <td>${escapeHtml(p.pass_type)}</td>
                            <td>${escapeHtml(p.valid_from)} → ${escapeHtml(p.valid_to)}</td>
                            <td>${statusBadge(p.status)}</td>
                            <td>${p.status === "active" ? `<button type="button" class="btn btn-primary btn-sm pass-qr-btn" data-id="${p.id}">Show Today's QR</button>` : "-"}</td>
                        </tr>`).join("") || `<tr><td colspan="5" class="empty-box">No active passes yet.</td></tr>`}</tbody>
                </table></div>
            </div>
            <div class="card">
                <div class="card-head"><h3>My Pass Applications (${apps.length})</h3></div>
                <div class="table-wrap"><table>
                    <thead><tr><th>ID</th><th>Type</th><th>Institution</th><th>Status</th><th>Admin Note</th></tr></thead>
                    <tbody>${apps.map((a) => `
                        <tr><td>#${a.id}</td><td>${escapeHtml(a.pass_type)}</td><td>${escapeHtml(a.institution || "-")}</td><td>${statusBadge(a.status)}</td><td>${escapeHtml(a.admin_note || "-")}</td></tr>`).join("") || `<tr><td colspan="5" class="empty-box">No applications submitted yet.</td></tr>`}</tbody>
                </table></div>
            </div>
        `;

        document.getElementById("pass-apply-form").onsubmit = async (event) => {
            event.preventDefault();
            try {
                await apiRequest("/api/v1/passes/applications", {
                    method: "POST",
                    body: {
                        pass_type: document.getElementById("pa-type").value,
                        route_id: document.getElementById("pa-route").value ? Number(document.getElementById("pa-route").value) : null,
                        institution: document.getElementById("pa-inst").value.trim() || null,
                        id_number: document.getElementById("pa-idno").value.trim() || null,
                    },
                });
                renderPassengerPasses(stage);
            } catch (err) {
                document.getElementById("pass-apply-msg").innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
            }
        };
        stage.querySelectorAll(".pass-qr-btn").forEach((btn) => {
            btn.onclick = async () => {
                try {
                    const qr = await apiRequest(`/api/v1/passes/${btn.dataset.id}/qr`);
                    showModal(`Daily Pass QR (${qr.valid_date})`, `<div class="qr-box">${escapeHtml(qr.qr_text)}</div>`);
                } catch (err) {
                    window.alert(err.message);
                }
            };
        });
    } catch (err) {
        stage.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
    }
}
