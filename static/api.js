// Shared API, formatting, token, and modal helpers for all TransitOS screens.

const TOKEN_KEY = "transitos_token";

function getToken() {
    return localStorage.getItem(TOKEN_KEY) || "";
}

function setToken(token) {
    if (token) {
        localStorage.setItem(TOKEN_KEY, token);
    } else {
        localStorage.removeItem(TOKEN_KEY);
    }
}

async function apiRequest(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    const token = getToken();
    if (token) {
        headers.Authorization = `Bearer ${token}`;
    }
    let body = options.body;
    if (body && !(body instanceof FormData) && typeof body !== "string") {
        headers["Content-Type"] = "application/json";
        body = JSON.stringify(body);
    }

    let response;
    try {
        response = await fetch(path, { method: options.method || "GET", headers, body });
    } catch {
        throw new Error("Cannot reach server. Make sure python app.py is running.");
    }

    if (options.raw) {
        if (!response.ok) {
            throw new Error(`Download failed (${response.status}).`);
        }
        return response;
    }

    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(data.error || `Request failed (${response.status}).`);
    }
    return data;
}

function escapeHtml(value) {
    return String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#39;");
}

function formatRupees(paise) {
    const rupees = Number(paise || 0) / 100;
    return "₹" + rupees.toFixed(2).replace(/\.00$/, "");
}

function formatIst(utcIso) {
    if (!utcIso) return "-";
    const dt = new Date(utcIso);
    if (Number.isNaN(dt.getTime())) return escapeHtml(utcIso);
    return dt.toLocaleString("en-IN", {
        timeZone: "Asia/Kolkata",
        day: "2-digit",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
        hour12: true,
    });
}

function todayIstDate() {
    return new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
}

function utcToIstTimeInput(utcIso) {
    if (!utcIso) return "09:00";
    const dt = new Date(utcIso);
    if (Number.isNaN(dt.getTime())) return "09:00";
    return dt.toLocaleTimeString("en-GB", {
        timeZone: "Asia/Kolkata",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
    });
}

function istToUtcIso(dateStr, timeStr) {
    const dt = new Date(`${dateStr}T${timeStr}:00+05:30`);
    return dt.toISOString().slice(0, 19) + "Z";
}

function statusBadge(status) {
    const s = String(status || "").toLowerCase();
    const label = escapeHtml(s.replaceAll("_", " ") || "unknown");
    if (["active", "confirmed", "approved", "running", "completed", "boarded", "paid"].includes(s)) {
        return `<span class="badge badge-ok">${label}</span>`;
    }
    if (["pending", "pending_verification", "pay_on_bus", "maintenance", "scheduled"].includes(s)) {
        return `<span class="badge badge-warn">${label}</span>`;
    }
    return `<span class="badge badge-danger">${label}</span>`;
}

function showModal(title, bodyHtml, onReady, wide = false) {
    const backdrop = document.getElementById("modal-backdrop");
    backdrop.querySelector(".modal-box").classList.toggle("wide", Boolean(wide));
    document.getElementById("modal-title").textContent = title;
    const bodyEl = document.getElementById("modal-body");
    bodyEl.innerHTML = bodyHtml;
    backdrop.classList.remove("hidden");
    if (onReady) onReady(bodyEl);
}

function closeModal() {
    if (typeof stopLiveMapPolling === "function") {
        stopLiveMapPolling();
    }
    document.getElementById("modal-backdrop").classList.add("hidden");
    document.getElementById("modal-body").innerHTML = "";
}

function renderQrSvgHtml(qrText) {
    if (typeof window.qrcode !== "function" || !qrText) {
        return "";
    }
    try {
        const qr = window.qrcode(0, "M");
        qr.addData(String(qrText));
        qr.make();
        return `<div class="qr-svg-wrap">${qr.createSvgTag({ cellSize: 5, margin: 3, scalable: true })}</div>`;
    } catch {
        return "";
    }
}
