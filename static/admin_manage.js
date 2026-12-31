// Admin management screens: Buses, Stops & Routes, Conductors & Users, Passes, and Reports.
// Used by static/app.js when the signed-in user has role === "admin".

async function renderAdminBuses(stage) {
    stage.innerHTML = `<div class="card">Loading buses...</div>`;
    try {
        const res = await apiRequest("/api/v1/buses");
        const buses = res.items || [];
        const rows = buses
            .map(
                (b) => `
                <tr>
                    <td><strong>${escapeHtml(b.registration_no)}</strong></td>
                    <td>${escapeHtml(b.name)}</td>
                    <td>${escapeHtml(b.route_category)} · ${escapeHtml(b.bus_type)} (${escapeHtml(b.seat_type)})</td>
                    <td>${b.total_seats} seats${b.standing_capacity ? ` + ${b.standing_capacity} standing` : ""}</td>
                    <td>${b.has_ac ? "AC " : ""}${b.has_wifi ? "WiFi " : ""}${b.has_charging ? "Charging" : ""}</td>
                    <td>${statusBadge(b.status)}</td>
                    <td><button type="button" class="btn btn-outline btn-sm edit-bus-btn" data-id="${b.id}">Edit</button></td>
                </tr>
            `,
            )
            .join("");

        stage.innerHTML = `
            <div class="card">
                <div class="card-head">
                    <h3>Fleet &amp; Buses (${buses.length})</h3>
                    <button type="button" id="add-bus-btn" class="btn btn-primary">+ Add Bus</button>
                </div>
                <div class="table-wrap">
                    <table>
                        <thead><tr><th>Reg No</th><th>Name</th><th>Type</th><th>Capacity</th><th>Features</th><th>Status</th><th>Action</th></tr></thead>
                        <tbody>${rows || `<tr><td colspan="7" class="empty-box">No buses added yet.</td></tr>`}</tbody>
                    </table>
                </div>
            </div>
        `;
        const byId = Object.fromEntries(buses.map((b) => [String(b.id), b]));
        document.getElementById("add-bus-btn").onclick = () => openBusModal(null, () => renderAdminBuses(stage));
        stage.querySelectorAll(".edit-bus-btn").forEach((btn) => {
            btn.onclick = () => openBusModal(byId[btn.dataset.id], () => renderAdminBuses(stage));
        });
    } catch (err) {
        stage.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
    }
}

function openBusModal(bus, onSaved) {
    showModal(
        bus ? `Edit Bus ${bus.registration_no}` : "Add New Bus",
        `
        <div id="bus-msg"></div>
        <form id="bus-form">
            <div class="form-grid">
                <div class="form-group"><label>Registration No</label><input id="mb-reg" type="text" required value="${escapeHtml(bus?.registration_no || "")}"></div>
                <div class="form-group"><label>Bus Name</label><input id="mb-name" type="text" required value="${escapeHtml(bus?.name || "")}"></div>
            </div>
            <div class="form-grid">
                <div class="form-group"><label>Category</label>
                    <select id="mb-cat">
                        ${["short", "medium", "long"].map((v) => `<option value="${v}" ${bus?.route_category === v ? "selected" : ""}>${v}</option>`).join("")}
                    </select>
                </div>
                <div class="form-group"><label>Bus Type</label>
                    <select id="mb-type">
                        ${["ordinary", "deluxe", "volvo", "electric"].map((v) => `<option value="${v}" ${bus?.bus_type === v ? "selected" : ""}>${v}</option>`).join("")}
                    </select>
                </div>
                <div class="form-group"><label>Seat Type</label>
                    <select id="mb-seat">
                        ${["seater", "semi_sleeper", "sleeper"].map((v) => `<option value="${v}" ${bus?.seat_type === v ? "selected" : ""}>${v}</option>`).join("")}
                    </select>
                </div>
            </div>
            <div class="form-grid">
                <div class="form-group"><label>Total Seats</label><input id="mb-seats" type="number" min="1" max="100" required value="${bus?.total_seats || 36}"></div>
                <div class="form-group"><label>Standing Capacity</label><input id="mb-stand" type="number" min="0" max="100" value="${bus?.standing_capacity ?? 0}"></div>
                <div class="form-group"><label>Status</label>
                    <select id="mb-status">
                        ${["active", "maintenance", "retired"].map((v) => `<option value="${v}" ${bus?.status === v ? "selected" : ""}>${v}</option>`).join("")}
                    </select>
                </div>
            </div>
            <div class="toolbar" style="margin: 10px 0;">
                <label><input id="mb-ac" type="checkbox" ${bus?.has_ac ? "checked" : ""}> AC</label>
                <label><input id="mb-wifi" type="checkbox" ${bus?.has_wifi ? "checked" : ""}> WiFi</label>
                <label><input id="mb-chg" type="checkbox" ${bus?.has_charging ? "checked" : ""}> Charging</label>
                <label><input id="mb-women" type="checkbox" ${bus ? (bus.has_women_seats ? "checked" : "") : "checked"}> Women Seats (1-4)</label>
            </div>
            <button type="submit" class="btn btn-primary" style="width: 100%; justify-content: center;">Save Bus</button>
        </form>
        `,
        () => {
            document.getElementById("bus-form").onsubmit = async (event) => {
                event.preventDefault();
                const payload = {
                    registration_no: document.getElementById("mb-reg").value.trim(),
                    name: document.getElementById("mb-name").value.trim(),
                    route_category: document.getElementById("mb-cat").value,
                    bus_type: document.getElementById("mb-type").value,
                    seat_type: document.getElementById("mb-seat").value,
                    total_seats: Number(document.getElementById("mb-seats").value),
                    standing_capacity: Number(document.getElementById("mb-stand").value),
                    status: document.getElementById("mb-status").value,
                    has_ac: document.getElementById("mb-ac").checked,
                    has_wifi: document.getElementById("mb-wifi").checked,
                    has_charging: document.getElementById("mb-chg").checked,
                    has_gps: true,
                    has_women_seats: document.getElementById("mb-women").checked,
                };
                try {
                    if (bus) {
                        await apiRequest(`/api/v1/buses/${bus.id}`, { method: "PUT", body: payload });
                    } else {
                        await apiRequest("/api/v1/buses", { method: "POST", body: payload });
                    }
                    closeModal();
                    onSaved();
                } catch (err) {
                    document.getElementById("bus-msg").innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
                }
            };
        },
    );
}

async function renderAdminRoutes(stage) {
    stage.innerHTML = `<div class="card">Loading routes and stops...</div>`;
    try {
        const [routesRes, stopsRes] = await Promise.all([apiRequest("/api/v1/routes"), apiRequest("/api/v1/stops")]);
        const routes = routesRes.items || [];
        const stops = stopsRes.items || [];

        const routeCards = routes
            .map((r) => {
                const stopsText = (r.stops || [])
                    .map((s) => `${s.seq}. ${escapeHtml(s.name)} (${s.minutes_from_origin}m · ${formatRupees(s.fare_from_origin_paise)})`)
                    .join(" → ");
                return `
                <div style="border:1px solid var(--line); border-radius:10px; padding:14px; margin-bottom:12px;">
                    <div class="card-head" style="margin-bottom:6px;">
                        <div><strong>${escapeHtml(r.route_no)} — ${escapeHtml(r.name)}</strong> <small>(Min fare: ${formatRupees(r.min_fare_paise)})</small></div>
                        <button type="button" class="btn btn-outline btn-sm edit-route-btn" data-id="${r.id}">Edit Route</button>
                    </div>
                    <p style="font-size:13px; color:var(--muted); line-height:1.5;">${stopsText}</p>
                </div>`;
            })
            .join("");

        const stopRows = stops
            .map(
                (s) => `
                <tr>
                    <td>#${s.id}</td>
                    <td><strong>${escapeHtml(s.name)}</strong>${s.name_hi ? ` (${escapeHtml(s.name_hi)})` : ""}</td>
                    <td>${escapeHtml(s.landmark || "-")}</td>
                    <td>${s.lat.toFixed(4)}, ${s.lng.toFixed(4)}</td>
                </tr>`,
            )
            .join("");

        stage.innerHTML = `
            <div class="card">
                <div class="card-head">
                    <h3>Routes &amp; Stop Fares (${routes.length})</h3>
                    <button type="button" id="add-route-btn" class="btn btn-primary">+ Add Route</button>
                </div>
                ${routeCards || `<div class="empty-box">No routes found.</div>`}
            </div>
            <div class="card">
                <div class="card-head">
                    <h3>Active Bus Stops (${stops.length})</h3>
                    <button type="button" id="add-stop-btn" class="btn btn-secondary">+ Add Stop</button>
                </div>
                <div class="table-wrap"><table><thead><tr><th>ID</th><th>Stop</th><th>Landmark</th><th>GPS</th></tr></thead><tbody>${stopRows}</tbody></table></div>
            </div>
        `;

        const routeMap = Object.fromEntries(routes.map((r) => [String(r.id), r]));
        document.getElementById("add-stop-btn").onclick = () => openStopModal(() => renderAdminRoutes(stage));
        document.getElementById("add-route-btn").onclick = () => openRouteModal(null, stops, () => renderAdminRoutes(stage));
        stage.querySelectorAll(".edit-route-btn").forEach((btn) => {
            btn.onclick = () => openRouteModal(routeMap[btn.dataset.id], stops, () => renderAdminRoutes(stage));
        });
    } catch (err) {
        stage.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
    }
}

function openStopModal(onSaved) {
    showModal(
        "Add Bus Stop",
        `
        <div id="stop-msg"></div>
        <form id="stop-form">
            <div class="form-group"><label>Stop Name</label><input id="st-name" type="text" required></div>
            <div class="form-group"><label>Hindi Name (optional)</label><input id="st-hi" type="text"></div>
            <div class="form-group"><label>Landmark (optional)</label><input id="st-land" type="text"></div>
            <div class="form-grid">
                <div class="form-group"><label>Latitude</label><input id="st-lat" type="number" step="0.0001" required value="31.1048"></div>
                <div class="form-group"><label>Longitude</label><input id="st-lng" type="number" step="0.0001" required value="77.1734"></div>
            </div>
            <button type="submit" class="btn btn-primary" style="width:100%; justify-content:center;">Save Stop</button>
        </form>
        `,
        () => {
            document.getElementById("stop-form").onsubmit = async (event) => {
                event.preventDefault();
                try {
                    await apiRequest("/api/v1/stops", {
                        method: "POST",
                        body: {
                            name: document.getElementById("st-name").value.trim(),
                            name_hi: document.getElementById("st-hi").value.trim() || null,
                            landmark: document.getElementById("st-land").value.trim() || null,
                            lat: Number(document.getElementById("st-lat").value),
                            lng: Number(document.getElementById("st-lng").value),
                        },
                    });
                    closeModal();
                    onSaved();
                } catch (err) {
                    document.getElementById("stop-msg").innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
                }
            };
        },
    );
}

function openRouteModal(route, stops, onSaved) {
    const stopOptions = (selectedId) =>
        stops.map((s) => `<option value="${s.id}" ${s.id === selectedId ? "selected" : ""}>${escapeHtml(s.name)}</option>`).join("");
    const initialStops = route?.stops?.length
        ? route.stops
        : [
              { stop_id: stops[0]?.id || 1, minutes_from_origin: 0, distance_km: 0, fare_from_origin_paise: 0 },
              { stop_id: stops[1]?.id || 2, minutes_from_origin: 30, distance_km: 15, fare_from_origin_paise: 2500 },
          ];

    const buildRow = (item) => `
        <div class="route-stop-row form-grid" style="margin-bottom:8px; align-items:center;">
            <select class="rs-stop">${stopOptions(item.stop_id)}</select>
            <input class="rs-min" type="number" min="0" value="${item.minutes_from_origin}" placeholder="Mins">
            <input class="rs-km" type="number" min="0" step="0.1" value="${item.distance_km}" placeholder="Km">
            <input class="rs-fare" type="number" min="0" value="${Math.round(item.fare_from_origin_paise / 100)}" placeholder="Fare ₹">
        </div>`;

    showModal(
        route ? `Edit Route ${route.route_no}` : "Add New Route",
        `
        <div id="route-msg"></div>
        <form id="route-form">
            <div class="form-grid">
                <div class="form-group"><label>Route No</label><input id="rt-no" type="text" required value="${escapeHtml(route?.route_no || "")}"></div>
                <div class="form-group"><label>Min Fare (₹)</label><input id="rt-min" type="number" min="0" value="${Math.round((route?.min_fare_paise ?? 1000) / 100)}"></div>
            </div>
            <div class="form-group"><label>Route Name</label><input id="rt-name" type="text" required value="${escapeHtml(route?.name || "")}"></div>
            <div class="card-head" style="margin:8px 0;">
                <label style="margin:0;">Ordered Stops (Stop | Mins | Km | Fare ₹)</label>
                <button type="button" id="rt-add-row" class="btn btn-outline btn-sm">+ Add Stop Row</button>
            </div>
            <div id="rt-rows">${initialStops.map(buildRow).join("")}</div>
            <button type="submit" class="btn btn-primary" style="width:100%; justify-content:center; margin-top:10px;">Save Route</button>
        </form>
        `,
        () => {
            document.getElementById("rt-add-row").onclick = () => {
                document.getElementById("rt-rows").insertAdjacentHTML("beforeend", buildRow({ stop_id: stops[0]?.id || 1, minutes_from_origin: 0, distance_km: 0, fare_from_origin_paise: 0 }));
            };
            document.getElementById("route-form").onsubmit = async (event) => {
                event.preventDefault();
                const stopList = Array.from(document.querySelectorAll(".route-stop-row")).map((row) => ({
                    stop_id: Number(row.querySelector(".rs-stop").value),
                    minutes_from_origin: Number(row.querySelector(".rs-min").value),
                    distance_km: Number(row.querySelector(".rs-km").value),
                    fare_from_origin_paise: Math.round(Number(row.querySelector(".rs-fare").value) * 100),
                }));
                const payload = {
                    route_no: document.getElementById("rt-no").value.trim(),
                    name: document.getElementById("rt-name").value.trim(),
                    min_fare_paise: Math.round(Number(document.getElementById("rt-min").value) * 100),
                    stops: stopList,
                };
                try {
                    if (route) {
                        await apiRequest(`/api/v1/routes/${route.id}`, { method: "PUT", body: payload });
                    } else {
                        await apiRequest("/api/v1/routes", { method: "POST", body: payload });
                    }
                    closeModal();
                    onSaved();
                } catch (err) {
                    document.getElementById("route-msg").innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
                }
            };
        },
    );
}

async function renderAdminUsers(stage, currentUser) {
    stage.innerHTML = `
        <div class="card">
            <div class="card-head">
                <h3>Users, Conductors &amp; Drivers</h3>
                <button type="button" id="add-staff-btn" class="btn btn-primary">+ Add Staff</button>
            </div>
            <div class="toolbar">
                <div>
                    <label>Role</label>
                    <select id="u-role">
                        <option value="conductor">Conductors</option>
                        <option value="">All Roles</option>
                        <option value="driver">Drivers</option>
                        <option value="passenger">Passengers</option>
                        <option value="student">Students</option>
                        <option value="admin">Admins</option>
                    </select>
                </div>
                <div style="min-width:220px;"><label>Search Name / Email</label><input id="u-q" type="text" placeholder="Type to filter..."></div>
                <button type="button" id="u-go" class="btn btn-secondary">Search</button>
            </div>
            <div id="users-table-wrap"><div class="empty-box">Loading...</div></div>
        </div>
    `;

    async function loadUsers() {
        const qs = new URLSearchParams();
        const role = document.getElementById("u-role").value;
        const q = document.getElementById("u-q").value.trim();
        if (role) qs.set("role", role);
        if (q) qs.set("q", q);
        const wrap = document.getElementById("users-table-wrap");
        try {
            const res = await apiRequest(`/api/v1/admin/users?${qs.toString()}`);
            const users = res.items || [];
            wrap.innerHTML = `
                <div class="table-wrap">
                    <table>
                        <thead><tr><th>ID</th><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Action</th></tr></thead>
                        <tbody>${users.map((u) => `
                            <tr>
                                <td>#${u.id}</td>
                                <td><strong>${escapeHtml(u.full_name)}</strong></td>
                                <td>${escapeHtml(u.email)}</td>
                                <td><span class="badge badge-info">${escapeHtml(u.role)}</span></td>
                                <td>${u.is_blocked ? statusBadge("blocked") : statusBadge("active")}</td>
                                <td>${u.id === currentUser.id ? "<small>You</small>" : `<button type="button" class="btn btn-sm ${u.is_blocked ? "btn-primary" : "btn-danger"} blk-btn" data-id="${u.id}" data-blk="${u.is_blocked ? "0" : "1"}">${u.is_blocked ? "Unblock" : "Block"}</button>`}</td>
                            </tr>`).join("")}
                        </tbody>
                    </table>
                </div>`;
            wrap.querySelectorAll(".blk-btn").forEach((btn) => {
                btn.onclick = async () => {
                    try {
                        await apiRequest(`/api/v1/admin/users/${btn.dataset.id}/block`, { method: "PATCH", body: { is_blocked: btn.dataset.blk === "1" } });
                        loadUsers();
                    } catch (err) {
                        window.alert(err.message);
                    }
                };
            });
        } catch (err) {
            wrap.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
        }
    }

    document.getElementById("u-go").onclick = loadUsers;
    document.getElementById("u-role").onchange = loadUsers;
    document.getElementById("add-staff-btn").onclick = () => openStaffModal(loadUsers);
    loadUsers();
}

function openStaffModal(onSaved) {
    showModal(
        "Create Staff Account",
        `
        <div id="stf-msg"></div>
        <form id="stf-form">
            <div class="form-group"><label>Role</label><select id="sf-role"><option value="conductor">Conductor</option><option value="driver">Driver</option></select></div>
            <div class="form-group"><label>Full Name</label><input id="sf-name" type="text" required></div>
            <div class="form-group"><label>Email</label><input id="sf-email" type="email" required></div>
            <div class="form-group"><label>Mobile (optional)</label><input id="sf-mob" type="text"></div>
            <div class="form-group"><label>Password (leave blank to auto-generate)</label><input id="sf-pass" type="text"></div>
            <button type="submit" class="btn btn-primary" style="width:100%; justify-content:center;">Create Staff</button>
        </form>
        `,
        () => {
            document.getElementById("stf-form").onsubmit = async (event) => {
                event.preventDefault();
                try {
                    const res = await apiRequest("/api/v1/admin/staff", {
                        method: "POST",
                        body: {
                            role: document.getElementById("sf-role").value,
                            full_name: document.getElementById("sf-name").value.trim(),
                            email: document.getElementById("sf-email").value.trim(),
                            mobile: document.getElementById("sf-mob").value.trim() || null,
                            password: document.getElementById("sf-pass").value,
                        },
                    });
                    if (res.temporary_password) {
                        document.getElementById("stf-msg").innerHTML = `<div class="alert alert-ok">Created! Temporary password: <strong>${escapeHtml(res.temporary_password)}</strong></div>`;
                        onSaved();
                    } else {
                        closeModal();
                        onSaved();
                    }
                } catch (err) {
                    document.getElementById("stf-msg").innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
                }
            };
        },
    );
}

async function renderAdminPasses(stage) {
    stage.innerHTML = `<div class="card">Loading bus pass applications...</div>`;
    try {
        const [appsRes, passesRes] = await Promise.all([apiRequest("/api/v1/passes/applications"), apiRequest("/api/v1/passes")]);
        const apps = appsRes.applications || [];
        const passes = passesRes.passes || [];

        stage.innerHTML = `
            <div class="card">
                <div class="card-head"><h3>Scan / Verify TransitOS QR (Bus Pass or Ticket)</h3></div>
                <div id="qr-verify-msg"></div>
                <form id="qr-verify-form" class="toolbar" style="margin-bottom:0;">
                    <div style="flex:1; min-width:260px;">
                        <label for="qr-verify-input">Paste Scanned QR Code (ST1|P|... or ST1|B|...)</label>
                        <input id="qr-verify-input" type="text" required placeholder="e.g. ST1|P|1|2026-12-28|...">
                    </div>
                    <button type="submit" class="btn btn-primary">Verify QR</button>
                </form>
            </div>
            <div class="card">
                <div class="card-head"><h3>Pass Applications (${apps.length})</h3></div>
                <div class="table-wrap"><table>
                    <thead><tr><th>ID</th><th>Applicant</th><th>Type</th><th>Details</th><th>Status</th><th>Actions</th></tr></thead>
                    <tbody>${apps.map((a) => `
                        <tr>
                            <td>#${a.id}</td>
                            <td><strong>${escapeHtml(a.full_name)}</strong><br><small>${escapeHtml(a.email)}</small></td>
                            <td>${escapeHtml(a.pass_type)}</td>
                            <td>${escapeHtml(a.institution || "-")} ${a.id_number ? `(${escapeHtml(a.id_number)})` : ""}</td>
                            <td>${statusBadge(a.status)}</td>
                            <td>${a.status === "pending"
                                ? `<button type="button" class="btn btn-primary btn-sm pass-act" data-id="${a.id}" data-act="approve">Approve</button>
                                   <button type="button" class="btn btn-danger btn-sm pass-act" data-id="${a.id}" data-act="reject">Reject</button>`
                                : `<small>${escapeHtml(a.admin_note || "Reviewed")}</small>`}</td>
                        </tr>`).join("") || `<tr><td colspan="6" class="empty-box">No applications yet.</td></tr>`}</tbody>
                </table></div>
            </div>
            <div class="card">
                <div class="card-head"><h3>Issued Bus Passes (${passes.length})</h3></div>
                <div class="table-wrap"><table>
                    <thead><tr><th>Code</th><th>Holder</th><th>Type</th><th>Valid</th><th>Status</th><th>Action</th></tr></thead>
                    <tbody>${passes.map((p) => `
                        <tr>
                            <td><strong>${escapeHtml(p.pass_code)}</strong></td>
                            <td>${escapeHtml(p.full_name)}</td>
                            <td>${escapeHtml(p.pass_type)}</td>
                            <td>${escapeHtml(p.valid_from)} → ${escapeHtml(p.valid_to)}</td>
                            <td>${statusBadge(p.status)}</td>
                            <td>${p.status === "active" ? `<button type="button" class="btn btn-danger btn-sm rev-pass-btn" data-id="${p.id}">Revoke</button>` : "-"}</td>
                        </tr>`).join("") || `<tr><td colspan="6" class="empty-box">No issued passes yet.</td></tr>`}</tbody>
                </table></div>
            </div>
        `;
        document.getElementById("qr-verify-form").onsubmit = async (event) => {
            event.preventDefault();
            const msgBox = document.getElementById("qr-verify-msg");
            msgBox.innerHTML = "";
            try {
                const res = await apiRequest("/api/v1/qr/verify", {
                    method: "POST",
                    body: { qr_text: document.getElementById("qr-verify-input").value.trim() },
                });
                const conc = Number(res.concession_percent || 0);
                const details = res.kind === "pass"
                    ? `${escapeHtml(res.pass_code)} · ${escapeHtml(res.holder_name)} (${escapeHtml(res.pass_type)}${conc > 0 ? `, ${conc}% concession` : ""}, valid till ${escapeHtml(res.valid_to)})`
                    : `${escapeHtml(res.booking_code)} · ${escapeHtml(res.passenger_name)} (Seat #${res.seat_no}, ${escapeHtml(res.from_stop)} → ${escapeHtml(res.to_stop)})`;
                msgBox.innerHTML = `<div class="alert alert-ok">✅ ${escapeHtml(res.message)}: ${details}</div>`;
            } catch (err) {
                msgBox.innerHTML = `<div class="alert alert-error">❌ ${escapeHtml(err.message)}</div>`;
            }
        };
        stage.querySelectorAll(".pass-act").forEach((btn) => {
            btn.onclick = async () => {
                const note = window.prompt(`Optional note for ${btn.dataset.act}:`, "") ?? "";
                try {
                    await apiRequest(`/api/v1/passes/applications/${btn.dataset.id}/decide`, { method: "POST", body: { action: btn.dataset.act, admin_note: note } });
                    renderAdminPasses(stage);
                } catch (err) {
                    window.alert(err.message);
                }
            };
        });
        stage.querySelectorAll(".rev-pass-btn").forEach((btn) => {
            btn.onclick = async () => {
                try {
                    await apiRequest(`/api/v1/passes/${btn.dataset.id}/revoke`, { method: "POST" });
                    renderAdminPasses(stage);
                } catch (err) {
                    window.alert(err.message);
                }
            };
        });
    } catch (err) {
        stage.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
    }
}

async function renderAdminReports(stage) {
    stage.innerHTML = `
        <div class="card">
            <div class="card-head">
                <h3>Generate &amp; Save Periodic Reports</h3>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                    <button type="button" id="sr-print" class="btn btn-outline btn-sm" onclick="window.print()">Print / Save PDF</button>
                    <button type="button" id="sr-csv" class="btn btn-outline btn-sm">Download Saved Reports CSV</button>
                </div>
            </div>
            <div id="sr-msg"></div>
            <div class="toolbar">
                <div>
                    <label for="sr-type">Report Period</label>
                    <select id="sr-type">
                        <option value="daily">Daily Report</option>
                        <option value="weekly">Weekly Report</option>
                        <option value="monthly">Monthly Report</option>
                    </select>
                </div>
                <div>
                    <label for="sr-ref-date">Reference Date</label>
                    <input id="sr-ref-date" type="date" value="${todayIstDate()}">
                </div>
                <button type="button" id="sr-gen-btn" class="btn btn-primary">Generate &amp; Save Report</button>
                <div>
                    <label for="sr-filter">Show Saved</label>
                    <select id="sr-filter">
                        <option value="">All Saved</option>
                        <option value="daily">Daily</option>
                        <option value="weekly">Weekly</option>
                        <option value="monthly">Monthly</option>
                    </select>
                </div>
            </div>
            <div id="sr-body"><div class="empty-box">Loading saved reports...</div></div>
        </div>

        <div class="card">
            <div class="card-head">
                <h3>Occupancy &amp; Bookings Reports</h3>
                <button type="button" id="rep-csv" class="btn btn-primary">Download Bookings CSV</button>
            </div>
            <div class="toolbar">
                <div><label for="rep-date">Filter by Date</label><input id="rep-date" type="date"></div>
                <button type="button" id="rep-load" class="btn btn-secondary">Load Reports</button>
            </div>
            <div id="rep-body"></div>
        </div>
    `;

    async function downloadCsv(url, filename) {
        try {
            const resp = await apiRequest(url, { raw: true });
            const blob = await resp.blob();
            const a = document.createElement("a");
            a.href = URL.createObjectURL(blob);
            a.download = filename;
            a.click();
            URL.revokeObjectURL(a.href);
        } catch (err) {
            window.alert(err.message);
        }
    }

    async function loadSavedReports() {
        const body = document.getElementById("sr-body");
        const filterType = document.getElementById("sr-filter").value;
        const qs = filterType ? `?report_type=${encodeURIComponent(filterType)}` : "";
        try {
            const res = await apiRequest(`/api/v1/admin/reports/saved${qs}`);
            const rows = res.items || [];
            body.innerHTML = `
                <div class="table-wrap"><table>
                    <thead>
                        <tr><th>ID</th><th>Type</th><th>Period</th><th>Trips</th><th>Bookings</th><th>Cancelled</th><th>Revenue</th><th>Passes</th><th>Saved By &amp; Time</th></tr>
                    </thead>
                    <tbody>${rows.map((r) => `
                        <tr>
                            <td>#${r.id}</td>
                            <td><span class="badge badge-info">${escapeHtml(r.report_type)}</span></td>
                            <td>${escapeHtml(r.period_start)} → ${escapeHtml(r.period_end)}</td>
                            <td>${r.total_trips}</td>
                            <td>${r.total_bookings}</td>
                            <td>${r.cancelled_bookings}</td>
                            <td><strong>${formatRupees(r.total_revenue_paise)}</strong></td>
                            <td>${r.passes_issued}</td>
                            <td>${escapeHtml(r.generated_by_name)}<br><small>${formatIst(r.created_at)}</small></td>
                        </tr>`).join("") || `<tr><td colspan="9" class="empty-box">No saved reports yet. Choose Daily, Weekly, or Monthly above and click <strong>Generate &amp; Save Report</strong>.</td></tr>`}</tbody>
                </table></div>`;
        } catch (err) {
            body.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
        }
    }

    async function loadReports() {
        const dt = document.getElementById("rep-date").value;
        const qs = dt ? `?date=${encodeURIComponent(dt)}` : "";
        const body = document.getElementById("rep-body");
        body.innerHTML = `<div class="empty-box">Loading reports...</div>`;
        try {
            const [occ, bks] = await Promise.all([apiRequest(`/api/v1/admin/reports/occupancy${qs}`), apiRequest(`/api/v1/admin/reports/bookings${qs}`)]);
            body.innerHTML = `
                <h4 style="margin:8px 0; color:var(--aubergine);">Trip Occupancy (${occ.items.length})</h4>
                <div class="table-wrap" style="margin-bottom:18px;"><table>
                    <thead><tr><th>Trip</th><th>Date</th><th>Route</th><th>Bus</th><th>Booked</th><th>Revenue</th></tr></thead>
                    <tbody>${occ.items.map((o) => `<tr><td>#${o.trip_id}</td><td>${escapeHtml(o.trip_date)}</td><td>${escapeHtml(o.route_no)}</td><td>${escapeHtml(o.registration_no)}</td><td>${o.booked_seats}/${o.total_seats} (${o.occupancy_percent}%)</td><td>${formatRupees(o.revenue_paise)}</td></tr>`).join("") || `<tr><td colspan="6" class="empty-box">No trips.</td></tr>`}</tbody>
                </table></div>
                <h4 style="margin:8px 0; color:var(--aubergine);">Bookings (${bks.items.length})</h4>
                <div class="table-wrap"><table>
                    <thead><tr><th>Code</th><th>Passenger</th><th>Route</th><th>Seat</th><th>Segment</th><th>Fare &amp; Payment</th><th>Status</th></tr></thead>
                    <tbody>${bks.items.map((b) => `<tr><td>${escapeHtml(b.booking_code)}</td><td>${escapeHtml(b.passenger_name)}${b.passenger_mobile ? `<br><small>${escapeHtml(b.passenger_mobile)}</small>` : ""}</td><td>${escapeHtml(b.route_no)}</td><td>#${b.seat_no}</td><td>${escapeHtml(b.from_stop)} → ${escapeHtml(b.to_stop)}</td><td><strong>${formatRupees(b.fare_paise)}</strong> ${statusBadge(b.payment_status || "pending_verification")}<br><small>${b.payment_method === "cash_on_bus" ? "Cash on Bus" : `UPI: ${escapeHtml(b.payment_reference || "-")}`}</small></td><td>${statusBadge(b.status)}</td></tr>`).join("") || `<tr><td colspan="7" class="empty-box">No bookings yet.</td></tr>`}</tbody>
                </table></div>`;
        } catch (err) {
            body.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
        }
    }

    document.getElementById("sr-gen-btn").onclick = async () => {
        const msgBox = document.getElementById("sr-msg");
        msgBox.innerHTML = "";
        try {
            const created = await apiRequest("/api/v1/admin/reports/generate", {
                method: "POST",
                body: {
                    report_type: document.getElementById("sr-type").value,
                    ref_date: document.getElementById("sr-ref-date").value,
                },
            });
            msgBox.innerHTML = `<div class="alert alert-ok">Saved ${escapeHtml(created.report_type)} report #${created.id} (${escapeHtml(created.period_start)} → ${escapeHtml(created.period_end)}).</div>`;
            loadSavedReports();
        } catch (err) {
            msgBox.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
        }
    };
    document.getElementById("sr-filter").onchange = loadSavedReports;
    document.getElementById("sr-csv").onclick = () => {
        const f = document.getElementById("sr-filter").value;
        downloadCsv(`/api/v1/admin/reports/saved?format=csv${f ? `&report_type=${encodeURIComponent(f)}` : ""}`, "saved_reports.csv");
    };
    document.getElementById("rep-load").onclick = loadReports;
    document.getElementById("rep-csv").onclick = () => {
        const dt = document.getElementById("rep-date").value;
        downloadCsv(`/api/v1/admin/reports/bookings?format=csv${dt ? `&date=${encodeURIComponent(dt)}` : ""}`, "bookings_report.csv");
    };

    loadSavedReports();
    loadReports();
}
