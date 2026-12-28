// Admin Payment QR, COD toggle, and Passenger Booking Payment Verification screen.
// Used by static/app.js when the Admin clicks "💳 Payments & QR".

function resizeQrFileToDataUrl(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = () => reject(new Error("Could not read selected image file."));
        reader.onload = () => {
            const img = new Image();
            img.onerror = () => reject(new Error("Selected file is not a valid image."));
            img.onload = () => {
                const maxSide = 420;
                const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
                const w = Math.max(1, Math.round(img.width * scale));
                const h = Math.max(1, Math.round(img.height * scale));
                const canvas = document.createElement("canvas");
                canvas.width = w;
                canvas.height = h;
                const ctx = canvas.getContext("2d");
                ctx.fillStyle = "#FFFFFF";
                ctx.fillRect(0, 0, w, h);
                ctx.drawImage(img, 0, 0, w, h);
                resolve(canvas.toDataURL("image/png"));
            };
            img.src = reader.result;
        };
        reader.readAsDataURL(file);
    });
}

function renderBookingsPaymentsRows(items) {
    if (!items.length) {
        return `<tr><td colspan="7" class="empty-box">No ticket bookings recorded yet.</td></tr>`;
    }
    return items.map((b) => {
        const methodLabel = b.payment_method === "cash_on_bus" ? "Pay on Bus (COD)" : "Online UPI QR";
        const refLine = b.payment_reference ? `<br><small>Ref: ${escapeHtml(b.payment_reference)}</small>` : "";
        const contactLines = [
            b.passenger_mobile ? `📱 ${escapeHtml(b.passenger_mobile)}` : "",
            b.passenger_email ? `✉️ ${escapeHtml(b.passenger_email)}` : "",
            b.passenger_age ? `Age ${b.passenger_age}` : "",
            b.boarding_note ? `Note: ${escapeHtml(b.boarding_note)}` : "",
        ].filter(Boolean).join("<br>");

        let actions = "-";
        if (b.status !== "cancelled") {
            if (b.payment_status === "pending_verification") {
                actions = `<button type="button" class="btn btn-primary btn-sm pay-mark-btn" data-id="${b.id}" data-status="paid">Verify Paid</button>`;
            } else if (b.payment_status === "pay_on_bus") {
                actions = `<button type="button" class="btn btn-secondary btn-sm pay-mark-btn" data-id="${b.id}" data-status="paid">Cash Collected</button>`;
            } else {
                actions = `<small>Verified</small>`;
            }
        }
        return `
            <tr>
                <td><strong>${escapeHtml(b.booking_code)}</strong><br><small>${formatIst(b.created_at)}</small></td>
                <td><strong>${escapeHtml(b.route_no || ("Trip #" + b.trip_id))}</strong> · Seat #${b.seat_no}<br><small>${escapeHtml(b.from_stop || "")} → ${escapeHtml(b.to_stop || "")}</small></td>
                <td><strong>${escapeHtml(b.passenger_name)}</strong>${contactLines ? `<br><small>${contactLines}</small>` : ""}</td>
                <td><strong>${formatRupees(b.fare_paise)}</strong><br><small>${methodLabel}</small>${refLine}</td>
                <td>${statusBadge(b.payment_status || "pending_verification")}</td>
                <td>${statusBadge(b.status)}</td>
                <td>${actions}</td>
            </tr>
        `;
    }).join("");
}

async function renderAdminPayments(stage) {
    stage.innerHTML = `<div class="card">Loading Payment QR settings &amp; bookings...</div>`;
    try {
        const [settings, bookingsRes] = await Promise.all([
            apiRequest("/api/v1/payment-settings"),
            apiRequest("/api/v1/bookings"),
        ]);
        const bookings = bookingsRes.items || [];
        let pendingQrData = undefined; // undefined = keep existing QR unless admin changes/clears it

        stage.innerHTML = `
            <div class="card">
                <div class="card-head">
                    <h3>💳 Merchant UPI QR &amp; COD Payment Settings</h3>
                    <small style="color:var(--muted);">Stored safely in TiDB Cloud (never committed to public GitHub)</small>
                </div>
                <div id="ps-msg"></div>
                <form id="ps-form" class="pay-settings-grid">
                    <div>
                        <div class="form-grid">
                            <div class="form-group">
                                <label for="ps-payee">Payee / Business Name</label>
                                <input id="ps-payee" type="text" required maxlength="120" value="${escapeHtml(settings.payee_name || "TransitOS Smart Bus")}">
                            </div>
                            <div class="form-group">
                                <label for="ps-upi">Your UPI ID (optional if QR uploaded)</label>
                                <input id="ps-upi" type="text" maxlength="120" placeholder="e.g. name@oksbi" value="${escapeHtml(settings.upi_id || "")}">
                            </div>
                        </div>
                        <div class="form-group">
                            <label for="ps-note">Payment Instruction Shown to Passengers</label>
                            <input id="ps-note" type="text" maxlength="255" value="${escapeHtml(settings.payment_note || "")}">
                        </div>
                        <div class="form-group">
                            <label for="ps-file">Upload Your Payment QR Image (PNG / JPG / WebP)</label>
                            <input id="ps-file" type="file" accept="image/png,image/jpeg,image/webp">
                        </div>
                        <label style="display:flex; align-items:center; gap:8px; margin-bottom:14px; cursor:pointer;">
                            <input id="ps-cod" type="checkbox" style="width:auto;" ${settings.allow_cod ? "checked" : ""}>
                            <span>Allow <strong>Pay on Bus (COD — Cash to Conductor)</strong> for passengers without UPI</span>
                        </label>
                        <div style="display:flex; gap:8px; flex-wrap:wrap;">
                            <button type="submit" class="btn btn-primary">Save Payment Settings</button>
                            <button type="button" id="ps-clear-qr" class="btn btn-outline">Remove Saved QR</button>
                        </div>
                    </div>
                    <div class="pay-qr-admin-box">
                        <label>Live QR Preview (shown to passengers)</label>
                        <div id="ps-preview-wrap">
                            ${settings.qr_image_data
                                ? `<img src="${settings.qr_image_data}" alt="Merchant Payment QR" class="pay-qr-img">`
                                : `<div class="empty-box" style="padding:18px;">No QR image saved yet.<br><small>Choose your QR photo on the left and click Save.</small></div>`}
                        </div>
                    </div>
                </form>
            </div>
            <div class="card">
                <div class="card-head">
                    <h3>Passenger Bookings &amp; Payment Records (${bookings.length})</h3>
                    <button type="button" id="pb-refresh" class="btn btn-outline btn-sm">Refresh</button>
                </div>
                <div class="table-wrap">
                    <table>
                        <thead><tr><th>Code</th><th>Trip &amp; Seat</th><th>Passenger Details</th><th>Fare &amp; Payment</th><th>Pay Status</th><th>Ticket</th><th>Verify</th></tr></thead>
                        <tbody>${renderBookingsPaymentsRows(bookings)}</tbody>
                    </table>
                </div>
            </div>
        `;

        document.getElementById("ps-file").onchange = async (event) => {
            const file = event.target.files && event.target.files[0];
            if (!file) return;
            const msgBox = document.getElementById("ps-msg");
            try {
                pendingQrData = await resizeQrFileToDataUrl(file);
                document.getElementById("ps-preview-wrap").innerHTML = `<img src="${pendingQrData}" alt="Preview QR" class="pay-qr-img">`;
                msgBox.innerHTML = `<div class="alert alert-ok">QR ready to save! Click <strong>Save Payment Settings</strong>.</div>`;
            } catch (err) {
                msgBox.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
            }
        };

        document.getElementById("ps-clear-qr").onclick = () => {
            pendingQrData = "";
            document.getElementById("ps-file").value = "";
            document.getElementById("ps-preview-wrap").innerHTML = `<div class="empty-box" style="padding:18px;">QR will be removed when you click Save.</div>`;
        };

        document.getElementById("ps-form").onsubmit = async (event) => {
            event.preventDefault();
            const msgBox = document.getElementById("ps-msg");
            const payload = {
                payee_name: document.getElementById("ps-payee").value.trim(),
                upi_id: document.getElementById("ps-upi").value.trim() || null,
                payment_note: document.getElementById("ps-note").value.trim(),
                allow_cod: document.getElementById("ps-cod").checked,
            };
            if (pendingQrData !== undefined) {
                payload.qr_image_data = pendingQrData;
            }
            try {
                await apiRequest("/api/v1/admin/payment-settings", { method: "PUT", body: payload });
                pendingQrData = undefined;
                msgBox.innerHTML = `<div class="alert alert-ok">Saved! Passengers will see these payment options immediately when booking seats.</div>`;
            } catch (err) {
                msgBox.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
            }
        };

        document.getElementById("pb-refresh").onclick = () => renderAdminPayments(stage);
        stage.querySelectorAll(".pay-mark-btn").forEach((btn) => {
            btn.onclick = async () => {
                try {
                    await apiRequest(`/api/v1/admin/bookings/${btn.dataset.id}/payment`, {
                        method: "PATCH",
                        body: { payment_status: btn.dataset.status },
                    });
                    renderAdminPayments(stage);
                } catch (err) {
                    window.alert(err.message);
                }
            };
        });
    } catch (err) {
        stage.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
    }
}
