// Passenger & Student screens: Search Buses, Seat Map Booking, My Bookings, and Bus Passes.
// Used by static/app.js when role is "passenger" or "student".

async function renderPassengerSearch(stage, currentUser) {
    stage.innerHTML = `<div class="card">Loading bus stops &amp; pass...</div>`;
    let stops = [];
    let passes = [];
    let firstPassQr = null;
    try {
        const [stopsRes, passesRes] = await Promise.all([
            apiRequest("/api/v1/stops"),
            apiRequest("/api/v1/passes").catch(() => ({ passes: [] })),
        ]);
        if (typeof activeTabKey !== "undefined" && activeTabKey !== "search") return;
        stops = stopsRes.items || [];
        passes = passesRes.passes || [];
        const todayStr = todayIstDate();
        const activePass = passes.find((p) => p.status === "active" && p.valid_from <= todayStr && todayStr <= p.valid_to);
        if (activePass) {
            firstPassQr = await apiRequest(`/api/v1/passes/${activePass.id}/qr`).catch(() => null);
        }
    } catch (err) {
        stage.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
        return;
    }

    const fromOptions = stops.map((s, idx) => `<option value="${s.id}" ${idx === 0 ? "selected" : ""}>${escapeHtml(s.name)}</option>`).join("");
    const toOptions = stops.map((s, idx) => `<option value="${s.id}" ${idx === Math.min(2, stops.length - 1) ? "selected" : ""}>${escapeHtml(s.name)}</option>`).join("");

    const concValue = firstPassQr ? Number(firstPassQr.concession_percent || 0) : 0;
    const concBadge = concValue > 0 ? `${concValue}% Concession` : "Standard Pass";
    const passStripHtml = firstPassQr
        ? `
        <div class="card login-pass-banner">
            <div class="login-pass-info">
                <span class="badge badge-ok">Active Bus Pass QR · ${escapeHtml(concBadge)}</span>
                <h3 style="margin:6px 0 4px;">🪪 Ready for Conductor Scan (${escapeHtml(firstPassQr.pass_code)})</h3>
                <p style="font-size:13px; color:var(--muted);">
                    Type: <strong>${escapeHtml((firstPassQr.pass_type || "").replaceAll("_", " "))}</strong> (${escapeHtml((firstPassQr.holder_category || "general").replaceAll("_", " "))}) ·
                    Valid till <strong>${escapeHtml(firstPassQr.valid_to)}</strong>
                </p>
                <div class="qr-box" style="font-size:11px; padding:7px 10px; margin:8px 0;">${escapeHtml(firstPassQr.qr_text)}</div>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                    <button type="button" id="home-show-qr-btn" class="btn btn-primary btn-sm">Full Screen QR</button>
                    <button type="button" id="home-all-passes-btn" class="btn btn-outline btn-sm">Open Bus Passes</button>
                </div>
            </div>
            <div class="qr-mini-box">
                <div class="qr-svg-wrap qr-mini">${renderQrSvgHtml(firstPassQr.qr_text).replace('<div class="qr-svg-wrap">', '').replace('</div>', '')}</div>
            </div>
        </div>`
        : "";

    stage.innerHTML = `
        <div class="hero-card">
            <div>
                <small>Passenger &amp; Student Portal</small>
                <h3>Welcome, ${escapeHtml(currentUser.full_name)}!</h3>
                <p>Search live buses, pick your seat, or show your daily Bus Pass QR to the conductor.</p>
            </div>
            <button type="button" id="hero-passes-btn" class="btn btn-primary">🪪 My Bus Passes &amp; QR</button>
        </div>
        ${passStripHtml}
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

    document.getElementById("hero-passes-btn").onclick = () => switchView("passes");
    const homeQrBtn = document.getElementById("home-show-qr-btn");
    if (homeQrBtn && firstPassQr) {
        homeQrBtn.onclick = () => showModal(`Daily Bus Pass QR (${firstPassQr.valid_date})`, buildPassQrModalHtml(firstPassQr));
    }
    const homeAllBtn = document.getElementById("home-all-passes-btn");
    if (homeAllBtn) {
        homeAllBtn.onclick = () => switchView("passes");
    }

    document.getElementById("search-form").onsubmit = runSearch;
    runSearch();
}

function buildPaymentBoxHtml(paySettings, farePaise) {
    const codOption = paySettings.allow_cod
        ? `<label class="pay-choice">
               <input type="radio" name="bk-pay-method" value="cash_on_bus">
               <span><strong>💵 Pay on Bus (COD)</strong><small>Reserve seat &amp; pay cash to conductor</small></span>
           </label>`
        : "";

    const qrVisual = paySettings.qr_image_data
        ? `<img src="${paySettings.qr_image_data}" alt="Scan UPI QR to pay" class="pay-qr-modal-img">`
        : `<div class="empty-box" style="padding:14px; border:1px dashed var(--line); border-radius:10px;">
               Merchant QR image not uploaded yet.<br>
               <small>Admin can upload her QR photo in <strong>💳 Payments &amp; QR</strong>.</small>
           </div>`;

    const upiRow = paySettings.upi_id
        ? `<div class="upi-copy-row">
               <span>UPI ID: <strong id="bk-upi-text">${escapeHtml(paySettings.upi_id)}</strong></span>
               <button type="button" id="bk-copy-upi" class="btn btn-outline btn-sm">Copy UPI ID</button>
           </div>`
        : "";

    return `
        <div class="pay-section">
            <label style="margin-bottom:8px;">2. Payment Method &amp; Save Payment Details</label>
            <div class="pay-method-tabs">
                <label class="pay-choice">
                    <input type="radio" name="bk-pay-method" value="upi_qr" checked>
                    <span><strong>📱 Pay Online (UPI QR)</strong><small>Pay ${formatRupees(farePaise)} &amp; save UTR</small></span>
                </label>
                ${codOption}
            </div>
            <div id="bk-upi-panel" class="pay-upi-panel">
                <div class="pay-payee-head">
                    <strong>${escapeHtml(paySettings.payee_name || "TransitOS Smart Bus")}</strong>
                    <span class="badge badge-info">Pay ${formatRupees(farePaise)}</span>
                </div>
                <p style="font-size:12px; color:var(--muted); margin:4px 0 8px;">${escapeHtml(paySettings.payment_note || "")}</p>
                <div class="pay-qr-center">${qrVisual}</div>
                ${upiRow}
                <div class="form-group" style="margin-top:10px; margin-bottom:0;">
                    <label for="bk-utr">UPI Transaction / UTR Reference No. *</label>
                    <input id="bk-utr" type="text" required minlength="4" maxlength="80" placeholder="Enter 12-digit UTR / Ref ID after paying">
                </div>
            </div>
            <div id="bk-cod-panel" class="pay-cod-panel hidden">
                Reserve your seat now and pay <strong>${formatRupees(farePaise)}</strong> in cash to the bus conductor when boarding.
            </div>
        </div>
    `;
}

async function openSeatBookingModal(tripItem, currentUser, onBooked) {
    showModal(`Select Seat · ${tripItem.bus_name}`, `<p>Loading bus interior &amp; payment details...</p>`, null, true);
    try {
        const [seatData, paySettings] = await Promise.all([
            apiRequest(`/api/v1/trips/${tripItem.trip_id}/seats?from_seq=${tripItem.from_seq}&to_seq=${tripItem.to_seq}`),
            apiRequest("/api/v1/payment-settings"),
        ]);
        let selectedSeat = null;

        showModal(
            `Book Seat · ${tripItem.route_no} (${tripItem.bus_name} · ${formatRupees(seatData.fare_paise)})`,
            `
            <div class="booking-layout">
                <div class="booking-bus-col">
                    <div id="bk-seat-pill" class="bk-seat-pill">Click an available <strong>Green</strong> seat inside the bus</div>
                    ${buildBusInteriorHtml(seatData)}
                </div>
                <div class="booking-form-col">
                    <div id="bk-msg"></div>
                    <form id="bk-form">
                        <label style="margin-bottom:8px;">1. Passenger Details</label>
                        <div class="form-grid">
                            <div class="form-group"><label for="bk-name">Full Name *</label><input id="bk-name" type="text" required maxlength="100" value="${escapeHtml(currentUser.full_name)}"></div>
                            <div class="form-group"><label for="bk-mobile">Mobile No. *</label><input id="bk-mobile" type="tel" required minlength="7" maxlength="20" placeholder="e.g. 9816012345"></div>
                        </div>
                        <div class="form-grid">
                            <div class="form-group"><label for="bk-email">Email</label><input id="bk-email" type="email" maxlength="150" value="${escapeHtml(currentUser.email || "")}"></div>
                            <div class="form-group"><label for="bk-age">Age (optional)</label><input id="bk-age" type="number" min="1" max="120" placeholder="e.g. 21"></div>
                            <div class="form-group"><label for="bk-gender">Gender *</label>
                                <select id="bk-gender">
                                    <option value="female">Female</option>
                                    <option value="male">Male</option>
                                    <option value="other">Other</option>
                                </select>
                            </div>
                        </div>
                        <div class="form-group">
                            <label for="bk-note">Boarding Point / Note (optional)</label>
                            <input id="bk-note" type="text" maxlength="160" placeholder="e.g. Boarding from Victory Tunnel stand">
                        </div>
                        ${buildPaymentBoxHtml(paySettings, seatData.fare_paise)}
                        <button type="submit" id="bk-submit" class="btn btn-primary" style="width:100%; justify-content:center; margin-top:14px;">
                            Confirm Booking &amp; Save Details (${formatRupees(seatData.fare_paise)})
                        </button>
                    </form>
                </div>
            </div>
            `,
            (bodyEl) => {
                bodyEl.querySelectorAll(".bus-seat-btn.available").forEach((btn) => {
                    btn.onclick = () => {
                        bodyEl.querySelectorAll(".bus-seat-btn").forEach((b) => b.classList.remove("selected"));
                        btn.classList.add("selected");
                        selectedSeat = Number(btn.dataset.seat);
                        const wNote = btn.dataset.women === "1" ? " (Women Reserved 1–4)" : "";
                        document.getElementById("bk-seat-pill").innerHTML = `Selected Seat: <strong>#${selectedSeat}${wNote}</strong> · Fare <strong>${formatRupees(seatData.fare_paise)}</strong>`;
                    };
                });

                const utrInput = document.getElementById("bk-utr");
                const upiPanel = document.getElementById("bk-upi-panel");
                const codPanel = document.getElementById("bk-cod-panel");
                bodyEl.querySelectorAll('input[name="bk-pay-method"]').forEach((radio) => {
                    radio.onchange = () => {
                        const isUpi = radio.value === "upi_qr";
                        upiPanel.classList.toggle("hidden", !isUpi);
                        codPanel.classList.toggle("hidden", isUpi);
                        utrInput.required = isUpi;
                    };
                });

                const copyBtn = document.getElementById("bk-copy-upi");
                if (copyBtn && paySettings.upi_id) {
                    copyBtn.onclick = async () => {
                        try {
                            await navigator.clipboard.writeText(paySettings.upi_id);
                            copyBtn.textContent = "Copied!";
                            setTimeout(() => { copyBtn.textContent = "Copy UPI ID"; }, 1500);
                        } catch {
                            window.prompt("Copy UPI ID:", paySettings.upi_id);
                        }
                    };
                }

                document.getElementById("bk-form").onsubmit = async (event) => {
                    event.preventDefault();
                    const msgBox = document.getElementById("bk-msg");
                    if (!selectedSeat) {
                        msgBox.innerHTML = `<div class="alert alert-error">Please select a Green seat inside the bus interior first.</div>`;
                        return;
                    }
                    const selectedMethod = bodyEl.querySelector('input[name="bk-pay-method"]:checked')?.value || "upi_qr";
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
                                passenger_mobile: document.getElementById("bk-mobile").value.trim(),
                                passenger_email: document.getElementById("bk-email").value.trim() || null,
                                passenger_age: document.getElementById("bk-age").value ? Number(document.getElementById("bk-age").value) : null,
                                passenger_gender: document.getElementById("bk-gender").value,
                                boarding_note: document.getElementById("bk-note").value.trim() || null,
                                payment_method: selectedMethod,
                                payment_reference: selectedMethod === "upi_qr" ? utrInput.value.trim() : "Cash to Conductor",
                                request_id: reqId,
                            },
                        });
                        const qr = await apiRequest(`/api/v1/bookings/${created.id}/qr`);
                        const payText = created.payment_method === "cash_on_bus"
                            ? "Pay on Bus (Cash to Conductor)"
                            : `UPI QR (Ref: ${created.payment_reference || "-"})`;
                        showModal(
                            "Ticket Confirmed!",
                            `<div class="alert alert-ok">Booking <strong>${escapeHtml(created.booking_code)}</strong> confirmed · Seat #${created.seat_no} · ${formatRupees(created.fare_paise)}</div>
                             <div class="card" style="padding:12px 14px; margin-bottom:12px;">
                                 <div><strong>Passenger:</strong> ${escapeHtml(created.passenger_name)} (${escapeHtml(created.passenger_mobile || "-")})</div>
                                 <div style="margin-top:4px;"><strong>Payment:</strong> ${escapeHtml(payText)} · ${statusBadge(created.payment_status)}</div>
                             </div>
                             <label>Show this Ticket QR to Conductor:</label>
                             <div class="qr-card-center">
                                 ${renderQrSvgHtml(qr.qr_text)}
                                 <div class="qr-box">${escapeHtml(qr.qr_text)}</div>
                             </div>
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
            true,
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
                    <thead><tr><th>Code</th><th>Route &amp; Stops</th><th>Seat</th><th>Passenger</th><th>Payment</th><th>Status</th><th>Actions</th></tr></thead>
                    <tbody>${items.map((b) => `
                        <tr>
                            <td><strong>${escapeHtml(b.booking_code)}</strong><br><small>${formatIst(b.created_at)}</small></td>
                            <td><strong>${escapeHtml(b.route_no || ("Trip #" + b.trip_id))}</strong> (${escapeHtml(b.registration_no || "")})<br><small>${escapeHtml(b.from_stop || ("Stop " + b.from_seq))} → ${escapeHtml(b.to_stop || ("Stop " + b.to_seq))}</small></td>
                            <td><strong>#${b.seat_no}</strong></td>
                            <td>${escapeHtml(b.passenger_name)}${b.passenger_mobile ? `<br><small>📱 ${escapeHtml(b.passenger_mobile)}</small>` : ""}</td>
                            <td><strong>${formatRupees(b.fare_paise)}</strong> · ${statusBadge(b.payment_status || "pending_verification")}<br><small>${b.payment_method === "cash_on_bus" ? "Cash on Bus" : `UPI Ref: ${escapeHtml(b.payment_reference || "-")}`}</small></td>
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
                    showModal(
                        `Ticket QR · ${qr.booking_code}`,
                        `<div class="qr-card-center">
                            <p style="font-size:13px; color:var(--muted); margin-bottom:10px;">Show this scannable QR to the conductor when boarding.</p>
                            ${renderQrSvgHtml(qr.qr_text)}
                            <div class="qr-box">${escapeHtml(qr.qr_text)}</div>
                        </div>
                        <div style="display:flex; gap:8px; justify-content:center;">
                            <button type="button" class="btn btn-primary" onclick="window.print()">Print / Save PDF</button>
                            <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button>
                        </div>`,
                    );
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

function buildPassQrModalHtml(qr) {
    const routeLabel = qr.route_no ? `${qr.route_no} — ${qr.route_name || ""}` : "All Routes";
    const conc = Number(qr.concession_percent || 0);
    const concLabel = conc > 0 ? `${conc}% Concession` : "Standard";
    const catLabel = (qr.holder_category || "general").replaceAll("_", " ");
    return `
        <div class="digital-pass-modal">
            <div class="pass-id-head">
                <div>
                    <small>TransitOS Digital Bus Pass</small>
                    <h4>${escapeHtml(qr.holder_name || "Pass Holder")}</h4>
                </div>
                <span class="badge badge-ok">${escapeHtml((qr.pass_type || "pass").replaceAll("_", " "))}</span>
            </div>
            <div class="qr-card-center" style="margin:12px 0;">
                ${renderQrSvgHtml(qr.qr_text)}
                <div class="qr-box" style="margin-top:10px;">${escapeHtml(qr.qr_text)}</div>
            </div>
            <div class="pass-meta-grid">
                <div><small>Pass Code</small><strong>${escapeHtml(qr.pass_code)}</strong></div>
                <div><small>Concession</small><strong>${escapeHtml(concLabel)} (${escapeHtml(catLabel)})</strong></div>
                <div><small>Route</small><strong>${escapeHtml(routeLabel)}</strong></div>
                <div><small>Valid Till (${escapeHtml(qr.valid_date)})</small><strong>${escapeHtml(qr.valid_to || "-")}</strong></div>
            </div>
            <p style="font-size:12px; color:var(--muted); margin:10px 0 12px; text-align:center;">
                Daily security QR auto-refreshes each day. Show this QR to the conductor to scan &amp; verify.
            </p>
            <div style="display:flex; gap:8px; justify-content:center;">
                <button type="button" class="btn btn-primary" onclick="window.print()">Print / Save PDF</button>
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Done</button>
            </div>
        </div>
    `;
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

        const todayStr = todayIstDate();
        const activeToday = passes.filter((p) => p.status === "active" && p.valid_from <= todayStr && todayStr <= p.valid_to);
        const dailyQrs = await Promise.all(
            activeToday.map((p) => apiRequest(`/api/v1/passes/${p.id}/qr`).catch(() => null)),
        );
        const validCards = dailyQrs.filter(Boolean);

        const digitalCardsHtml = validCards.length
            ? `<div class="digital-pass-grid">${validCards.map((qr) => {
                const conc = Number(qr.concession_percent || 0);
                const concLabel = conc > 0 ? `${conc}% OFF` : "Standard";
                return `
                <div class="digital-pass-card">
                    <div class="pass-id-head">
                        <div>
                            <small>TransitOS Scannable Pass QR</small>
                            <h4>${escapeHtml(qr.holder_name || "Pass Holder")}</h4>
                        </div>
                        <span class="badge badge-ok">${escapeHtml((qr.pass_type || "pass").replaceAll("_", " "))}</span>
                    </div>
                    <div class="qr-card-center" style="margin:10px 0;">
                        ${renderQrSvgHtml(qr.qr_text)}
                    </div>
                    <div class="pass-meta-grid">
                        <div><small>Pass Code</small><strong>${escapeHtml(qr.pass_code)}</strong></div>
                        <div><small>Concession</small><strong>${escapeHtml(concLabel)} (${escapeHtml((qr.holder_category || "general").replaceAll("_", " "))})</strong></div>
                        <div><small>Route</small><strong>${escapeHtml(qr.route_no || "All Routes")}</strong></div>
                        <div><small>Valid Till (${escapeHtml(qr.valid_date)})</small><strong>${escapeHtml(qr.valid_to || "-")}</strong></div>
                    </div>
                    <div class="qr-box" style="font-size:11px; padding:8px 10px;">${escapeHtml(qr.qr_text)}</div>
                    <button type="button" class="btn btn-primary pass-qr-btn" data-id="${qr.pass_id}" style="width:100%; justify-content:center;">Full Screen / Print Pass QR</button>
                </div>`;
            }).join("")}</div>`
            : `<div class="empty-box">No active pass for today yet. Apply below and get Admin approval to unlock your daily Bus Pass QR.</div>`;

        stage.innerHTML = `
            <div class="card">
                <div class="card-head">
                    <h3>🪪 Show My Bus Pass QR to Conductor</h3>
                    <small style="color:var(--muted);">Auto-generated daily QR ready for conductor scan</small>
                </div>
                ${digitalCardsHtml}
            </div>
            <div class="card">
                <div class="card-head"><h3>My Active &amp; Issued Passes (${passes.length})</h3></div>
                <div class="table-wrap"><table>
                    <thead><tr><th>Code</th><th>Type &amp; Concession</th><th>Valid Dates</th><th>Status</th><th>Daily QR</th></tr></thead>
                    <tbody>${passes.map((p) => {
                        const conc = Number(p.concession_percent || 0);
                        const concText = conc > 0 ? `${conc}% OFF` : "Standard";
                        return `
                        <tr>
                            <td><strong>${escapeHtml(p.pass_code)}</strong></td>
                            <td>${escapeHtml((p.pass_type || "").replaceAll("_", " "))}<br><small>${escapeHtml(concText)} · ${escapeHtml((p.holder_category || "general").replaceAll("_", " "))}</small></td>
                            <td>${escapeHtml(p.valid_from)} → ${escapeHtml(p.valid_to)}</td>
                            <td>${statusBadge(p.status)}</td>
                            <td>${p.status === "active" ? `<button type="button" class="btn btn-primary btn-sm pass-qr-btn" data-id="${p.id}">Show Today's QR</button>` : "-"}</td>
                        </tr>`;
                    }).join("") || `<tr><td colspan="5" class="empty-box">No active passes yet.</td></tr>`}</tbody>
                </table></div>
            </div>
            <div class="card">
                <div class="card-head"><h3>Apply for a Concession Bus Pass</h3></div>
                <div id="pass-apply-msg"></div>
                <form id="pass-apply-form" class="form-grid">
                    <div><label>Pass Type</label>
                        <select id="pa-type">
                            <option value="college_pass">College Student Pass (180 days · 100% Concession)</option>
                            <option value="women_card">Women Concession Card (365 days · 50% Concession)</option>
                            <option value="himcard">HimCard (365 days · 30–50% Concession)</option>
                            <option value="monthly">Monthly Pass (30 days · 20% Concession)</option>
                            <option value="quarterly">Quarterly Pass (90 days · 25% Concession)</option>
                        </select>
                    </div>
                    <div><label>Holder Category</label>
                        <select id="pa-cat">
                            <option value="general">General</option>
                            <option value="senior_citizen">Senior Citizen (50% Concession)</option>
                        </select>
                    </div>
                    <div><label>Route (optional)</label><select id="pa-route"><option value="">All Routes</option>${routeOpts}</select></div>
                    <div><label>College / Institution (required for College Pass)</label><input id="pa-inst" type="text" placeholder="e.g. HPU Shimla"></div>
                    <div><label>Student / ID Number</label><input id="pa-idno" type="text" placeholder="e.g. BCA-2026-01"></div>
                    <div style="display:flex; align-items:flex-end;"><button type="submit" class="btn btn-primary" style="width:100%; justify-content:center;">Submit Application</button></div>
                </form>
            </div>
            <div class="card">
                <div class="card-head"><h3>My Pass Applications (${apps.length})</h3></div>
                <div class="table-wrap"><table>
                    <thead><tr><th>ID</th><th>Type &amp; Category</th><th>Institution</th><th>Status</th><th>Admin Note</th></tr></thead>
                    <tbody>${apps.map((a) => `
                        <tr><td>#${a.id}</td><td>${escapeHtml((a.pass_type || "").replaceAll("_", " "))} <small>(${escapeHtml((a.holder_category || "general").replaceAll("_", " "))})</small></td><td>${escapeHtml(a.institution || "-")}</td><td>${statusBadge(a.status)}</td><td>${escapeHtml(a.admin_note || "-")}</td></tr>`).join("") || `<tr><td colspan="5" class="empty-box">No applications submitted yet.</td></tr>`}</tbody>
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
                        holder_category: document.getElementById("pa-cat").value,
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
                    showModal(`Daily Bus Pass QR (${qr.valid_date})`, buildPassQrModalHtml(qr));
                } catch (err) {
                    window.alert(err.message);
                }
            };
        });
    } catch (err) {
        stage.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
    }
}
