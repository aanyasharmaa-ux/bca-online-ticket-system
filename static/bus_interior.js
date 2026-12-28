// Visual Bus Interior seat map builder (driver cabin, aisle, inner seat icons, red=booked, green=available).
// Used by static/passenger.js inside the seat selection booking modal.

function renderSeatButtonHtml(seat) {
    const isBooked = seat.status === "occupied";
    const stateCls = isBooked ? "booked" : "available";
    const roleHint = seat.women_only ? " (Women reserved 1-4)" : "";
    const statusText = isBooked ? "Booked" : "Available";
    return `
        <button type="button"
                class="bus-seat-btn ${stateCls}${seat.women_only ? " is-women" : ""}"
                data-seat="${seat.seat_no}"
                data-women="${seat.women_only ? "1" : "0"}"
                title="Seat #${seat.seat_no} · ${statusText}${roleHint}"
                aria-label="Seat ${seat.seat_no} ${statusText}"
                ${isBooked ? "disabled" : ""}>
            <span class="seat-headrest"></span>
            <span class="seat-cushion">
                <span class="seat-num">${seat.seat_no}</span>
                ${seat.women_only ? `<span class="seat-w-tag">W</span>` : ""}
            </span>
        </button>
    `;
}

function buildSeatRowsHtml(seats) {
    if (!seats || !seats.length) {
        return `<div class="empty-box">No seats configured for this bus.</div>`;
    }
    const rows = [];
    let index = 0;
    const hasFiveBackBench = seats.length >= 5 && seats.length % 4 === 1;
    const limit = hasFiveBackBench ? seats.length - 5 : seats.length;

    while (index < limit) {
        const chunk = seats.slice(index, Math.min(index + 4, limit));
        const left = [chunk[0], chunk[1]].filter(Boolean).map(renderSeatButtonHtml).join("");
        const right = [chunk[2], chunk[3]].filter(Boolean).map(renderSeatButtonHtml).join("");
        rows.push(`
            <div class="bus-row">
                <div class="bus-pair">${left || `<span class="seat-empty-slot"></span>`}</div>
                <div class="bus-aisle" aria-hidden="true"></div>
                <div class="bus-pair">${right || `<span class="seat-empty-slot"></span>`}</div>
            </div>
        `);
        index += 4;
    }

    if (hasFiveBackBench) {
        const bench = seats.slice(limit).map(renderSeatButtonHtml).join("");
        rows.push(`<div class="bus-back-bench">${bench}</div>`);
    }
    return rows.join("");
}

function buildBusInteriorHtml(seatData) {
    const seats = seatData.seats || [];
    const bookedCount = seats.filter((s) => s.status === "occupied").length;
    const freeCount = seats.length - bookedCount;

    return `
        <div class="seat-legend">
            <span class="legend-item"><span class="legend-swatch swatch-free"></span>Available (${freeCount})</span>
            <span class="legend-item"><span class="legend-swatch swatch-booked"></span>Booked (${bookedCount})</span>
            <span class="legend-item"><span class="legend-swatch swatch-picked"></span>Selected</span>
            <span class="legend-item"><span class="legend-w-badge">W</span>Women 1–4</span>
        </div>
        <div class="bus-interior-shell">
            <div class="bus-windshield">Front Windshield · ${escapeHtml(seatData.registration_no || "TransitOS Bus")}</div>
            <div class="bus-cabin-front">
                <div class="bus-entry-door">🚪 Entry Door</div>
                <div class="bus-driver-cabin" title="Driver Seat">
                    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
                        <circle cx="12" cy="12" r="9" fill="none" stroke="#3A0F34" stroke-width="2.2"/>
                        <circle cx="12" cy="12" r="2.2" fill="#3A0F34"/>
                        <path d="M4 12h16M12 12v8" stroke="#3A0F34" stroke-width="2"/>
                    </svg>
                    <span>Driver</span>
                </div>
            </div>
            <div class="bus-cabin-aisle-label">
                <span>Window</span><span>Aisle</span><span>Window</span>
            </div>
            <div class="bus-cabin-rows">
                ${buildSeatRowsHtml(seats)}
            </div>
            <div class="bus-rear-bumper">Rear of Bus · ${seats.length} Total Seats</div>
        </div>
    `;
}
