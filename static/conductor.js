// Conductor & Driver screens: Scan/Verify Passenger Pass or Ticket QR and view Assigned Trips.
// Used by static/app.js when role is "conductor" or "driver".

function formatQrVerifyResult(res) {
    if (res.kind === "pass") {
        const conc = Number(res.concession_percent || 0);
        const concText = conc > 0 ? `${conc}% concession` : "Regular pass";
        const catText = (res.holder_category || "general").replaceAll("_", " ");
        return `
            <div class="alert alert-ok">
                <strong>✅ ${escapeHtml(res.message)}</strong><br>
                Holder: <strong>${escapeHtml(res.holder_name)}</strong> (${escapeHtml(catText)}) · Code: <strong>${escapeHtml(res.pass_code)}</strong><br>
                Type: ${escapeHtml((res.pass_type || "").replaceAll("_", " "))} · <strong>${escapeHtml(concText)}</strong> · Valid Till: ${escapeHtml(res.valid_to)}
            </div>`;
    }
    return `
        <div class="alert alert-ok">
            <strong>✅ ${escapeHtml(res.message)}</strong><br>
            Booking: <strong>${escapeHtml(res.booking_code)}</strong> · Passenger: <strong>${escapeHtml(res.passenger_name)}</strong> (Seat #${res.seat_no})<br>
            Route ${escapeHtml(res.route_no)}: ${escapeHtml(res.from_stop)} → ${escapeHtml(res.to_stop)}
        </div>`;
}

async function renderConductorScan(stage) {
    stage.innerHTML = `
        <div class="card">
            <div class="card-head">
                <h3>🔍 Scan / Verify Passenger Pass or Ticket QR</h3>
                <small style="color:var(--muted);">Accepts Passenger daily QR (ST1|P|...), Ticket QR (ST1|B|...), or Pass Code</small>
            </div>
            <div id="cond-qr-msg"></div>
            <form id="cond-qr-form" class="toolbar" style="margin-bottom:0;">
                <div style="flex:1; min-width:260px;">
                    <label for="cond-qr-input">Scanned QR Value or Pass Code</label>
                    <input id="cond-qr-input" type="text" required placeholder="e.g. ST1|P|120001|2026-12-30|... or PASS-0A882865">
                </div>
                <button type="submit" class="btn btn-primary">Verify Pass / Ticket</button>
            </form>
        </div>
    `;

    document.getElementById("cond-qr-form").onsubmit = async (event) => {
        event.preventDefault();
        const msgBox = document.getElementById("cond-qr-msg");
        msgBox.innerHTML = "";
        try {
            const res = await apiRequest("/api/v1/qr/verify", {
                method: "POST",
                body: { qr_text: document.getElementById("cond-qr-input").value.trim() },
            });
            msgBox.innerHTML = formatQrVerifyResult(res);
        } catch (err) {
            msgBox.innerHTML = `<div class="alert alert-error">❌ ${escapeHtml(err.message)}</div>`;
        }
    };
}

async function renderConductorTrips(stage, currentUser) {
    stage.innerHTML = `<div class="card">Loading your assigned trips...</div>`;
    try {
        const qs = currentUser.role === "conductor" ? `?conductor_id=${currentUser.id}` : "";
        const res = await apiRequest(`/api/v1/trips${qs}`);
        const trips = res.items || [];
        stage.innerHTML = `
            <div class="card">
                <div class="card-head"><h3>🚌 Assigned Bus Trips (${trips.length})</h3></div>
                <div class="table-wrap"><table>
                    <thead><tr><th>ID</th><th>Date &amp; IST</th><th>Route</th><th>Bus</th><th>Status</th><th>Track</th></tr></thead>
                    <tbody>${trips.map((t) => `
                        <tr>
                            <td>#${t.id}</td>
                            <td><strong>${escapeHtml(t.trip_date)}</strong><br><small>${formatIst(t.departure_time)}</small></td>
                            <td><strong>${escapeHtml(t.route_no)}</strong> · ${escapeHtml(t.route_name)}</td>
                            <td>${escapeHtml(t.registration_no)}</td>
                            <td>${statusBadge(t.status)}</td>
                            <td><button type="button" class="btn btn-outline btn-sm c-map-btn" data-id="${t.id}">Live Map 🚌</button></td>
                        </tr>`).join("") || `<tr><td colspan="6" class="empty-box">No trips assigned to you yet.</td></tr>`}</tbody>
                </table></div>
            </div>`;
        stage.querySelectorAll(".c-map-btn").forEach((btn) => {
            btn.onclick = () => openLiveMapModal(Number(btn.dataset.id), currentUser);
        });
    } catch (err) {
        stage.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
    }
}
