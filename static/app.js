// Main TransitOS entry script: Public Home page, Auth navigation, session restore, and sidebar routing.
// Used by static/index.html.

let currentUser = null;
let activeTabKey = "";

const ADMIN_TABS = [
    { key: "dashboard", label: "📊 Dashboard", sub: "Live fleet, route, and trip overview", render: renderAdminDashboard },
    { key: "trips", label: "🚌 Trips & Schedules", sub: "Assign and reassign conductors at runtime", render: renderAdminTrips },
    { key: "livemap", label: "🗺️ Live Bus Map", sub: "Zomato-style GPS tracking & road traffic status", render: renderLiveMapView },
    { key: "buses", label: "🚍 Buses", sub: "Manage buses, categories, and amenities", render: renderAdminBuses },
    { key: "routes", label: "🗺️ Routes & Stops", sub: "Edit routes, stops, timings, and fares", render: renderAdminRoutes },
    { key: "users", label: "👥 Conductors & Users", sub: "View 50+ conductors, add staff, and block users", render: renderAdminUsers },
    { key: "passes", label: "🪪 Bus Passes", sub: "Approve pass applications and manage passes", render: renderAdminPasses },
    { key: "reports", label: "📑 Reports", sub: "Save Daily/Weekly/Monthly reports & CSV export", render: renderAdminReports },
];

const PASSENGER_TABS = [
    { key: "search", label: "🚌 Search & Book", sub: "Find routes, check fares, and select seats", render: renderPassengerSearch },
    { key: "livemap", label: "🗺️ Live Bus Map", sub: "Track bus icon, next stop ETA & road traffic", render: renderLiveMapView },
    { key: "bookings", label: "🎟️ My Bookings", sub: "View ticket QR codes or cancel bookings", render: renderPassengerBookings },
    { key: "passes", label: "🪪 Bus Passes", sub: "Apply for monthly, college, or green passes", render: renderPassengerPasses },
];

function getTabsForRole(role) {
    if (role === "admin") return ADMIN_TABS;
    if (role === "passenger" || role === "student") return PASSENGER_TABS;
    return [];
}

function switchView(tabKey) {
    if (typeof stopLiveMapPolling === "function") stopLiveMapPolling();
    const tabs = getTabsForRole(currentUser.role);
    const stage = document.getElementById("view-stage");
    if (!tabs.length) {
        document.getElementById("page-title").textContent = "Staff Account Notice";
        document.getElementById("page-sub").textContent = "Role: " + currentUser.role;
        stage.innerHTML = `<div class="card"><h3>Conductor / Driver Portal Separate</h3><p style="margin-top:8px; color:var(--muted);">This portal is for <strong>Admin</strong> and <strong>Passenger/Student</strong> workflows. Use Logout below to sign in with an Admin or Passenger account.</p></div>`;
        return;
    }

    const tab = tabs.find((t) => t.key === tabKey) || tabs[0];
    activeTabKey = tab.key;
    document.querySelectorAll("#sidebar-nav .nav-item").forEach((el) => {
        el.classList.toggle("active", el.dataset.key === tab.key);
    });
    document.getElementById("page-title").textContent = tab.label;
    document.getElementById("page-sub").textContent = tab.sub;
    tab.render(stage, currentUser);
}

function openPortal(user) {
    currentUser = user;
    document.getElementById("home-screen").classList.add("hidden");
    document.getElementById("auth-screen").classList.add("hidden");
    document.getElementById("shell-screen").classList.remove("hidden");
    document.getElementById("portal-label").textContent = user.role === "admin" ? "Admin Portal" : "Passenger Portal";
    document.getElementById("user-badge-text").textContent = `${user.full_name} (${user.role})`;

    const tabs = getTabsForRole(user.role);
    document.getElementById("sidebar-nav").innerHTML = tabs
        .map((t) => `<button type="button" class="nav-item" data-key="${t.key}">${escapeHtml(t.label)}</button>`)
        .join("");
    document.querySelectorAll("#sidebar-nav .nav-item").forEach((btn) => {
        btn.onclick = () => switchView(btn.dataset.key);
    });
    switchView(tabs[0]?.key || "");
}

async function showHomeScreen() {
    if (typeof stopLiveMapPolling === "function") stopLiveMapPolling();
    currentUser = null;
    document.getElementById("shell-screen").classList.add("hidden");
    document.getElementById("auth-screen").classList.add("hidden");
    document.getElementById("home-screen").classList.remove("hidden");
    const box = document.getElementById("home-live-grid");
    try {
        const [routesRes, todayRes] = await Promise.all([
            apiRequest("/api/v1/routes"),
            apiRequest(`/api/v1/trips?date=${encodeURIComponent(todayIstDate())}`),
        ]);
        const routes = routesRes.items || [];
        let trips = todayRes.items || [];
        let scheduleTitle = "Today (IST)";
        if (!trips.length) {
            const allTripsRes = await apiRequest("/api/v1/trips");
            trips = (allTripsRes.items || []).filter((t) => t.status !== "cancelled");
            scheduleTitle = "Scheduled Buses";
        }
        const routeHtml = routes
            .map(
                (r) => `
                <tr>
                    <td><strong>${escapeHtml(r.route_no)}</strong></td>
                    <td>${escapeHtml(r.name)}</td>
                    <td>${(r.stops || []).length} stops</td>
                    <td>${formatRupees(r.min_fare_paise)}+</td>
                </tr>`,
            )
            .join("");
        const tripHtml = trips
            .slice(0, 6)
            .map(
                (t) => `
                <tr>
                    <td><strong>${escapeHtml(t.trip_date)}</strong><br><small>${formatIst(t.departure_time)}</small></td>
                    <td>${escapeHtml(t.route_no)} · ${escapeHtml(t.bus_name)}</td>
                    <td>${statusBadge(t.status)}</td>
                    <td><button type="button" class="btn btn-outline btn-sm home-track-btn" data-id="${t.id}">Track 🚌</button></td>
                </tr>`,
            )
            .join("");
        box.innerHTML = `
            <div class="form-grid" style="gap:18px;">
                <div class="table-wrap"><table><thead><tr><th>Route</th><th>Corridor</th><th>Stops</th><th>Min Fare</th></tr></thead><tbody>${routeHtml || `<tr><td colspan="4" class="empty-box">No active routes.</td></tr>`}</tbody></table></div>
                <div class="table-wrap"><table><thead><tr><th>${scheduleTitle}</th><th>Bus</th><th>Status</th><th>Live Map</th></tr></thead><tbody>${tripHtml || `<tr><td colspan="4" class="empty-box">No scheduled trips yet.</td></tr>`}</tbody></table></div>
            </div>`;
        box.querySelectorAll(".home-track-btn").forEach((btn) => {
            btn.onclick = () => openLiveMapModal(Number(btn.dataset.id), null);
        });
    } catch (err) {
        box.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
    }
}

function showAuthScreen(mode = "login", messageHtml = "") {
    if (typeof stopLiveMapPolling === "function") stopLiveMapPolling();
    currentUser = null;
    document.getElementById("home-screen").classList.add("hidden");
    document.getElementById("shell-screen").classList.add("hidden");
    document.getElementById("auth-screen").classList.remove("hidden");
    if (mode === "register") {
        document.getElementById("tab-register").click();
    } else {
        document.getElementById("tab-login").click();
    }
    document.getElementById("auth-message").innerHTML = messageHtml;
}

function bindEvents() {
    const tabLogin = document.getElementById("tab-login");
    const tabReg = document.getElementById("tab-register");
    const loginForm = document.getElementById("login-form");
    const regForm = document.getElementById("register-form");
    const authMsg = document.getElementById("auth-message");
    const openChat = () => document.getElementById("chat-panel").classList.remove("hidden");

    document.getElementById("home-login-btn").onclick = () => showAuthScreen("login");
    document.getElementById("hero-login-btn").onclick = () => showAuthScreen("login");
    document.getElementById("home-book-btn").onclick = () => showAuthScreen("login");
    document.getElementById("home-register-btn").onclick = () => showAuthScreen("register");
    document.getElementById("hero-register-btn").onclick = () => showAuthScreen("register");
    document.getElementById("home-map-btn").onclick = () => openLiveMapModal(null, null);
    document.getElementById("hero-map-btn").onclick = () => openLiveMapModal(null, null);
    document.getElementById("home-ai-btn").onclick = openChat;
    document.getElementById("hero-ai-btn").onclick = openChat;
    document.getElementById("back-home-btn").onclick = showHomeScreen;

    tabLogin.onclick = () => {
        tabLogin.classList.add("active");
        tabReg.classList.remove("active");
        loginForm.classList.remove("hidden");
        regForm.classList.add("hidden");
        authMsg.innerHTML = "";
    };
    tabReg.onclick = () => {
        tabReg.classList.add("active");
        tabLogin.classList.remove("active");
        regForm.classList.remove("hidden");
        loginForm.classList.add("hidden");
        authMsg.innerHTML = "";
    };

    loginForm.onsubmit = async (event) => {
        event.preventDefault();
        authMsg.innerHTML = "";
        try {
            const data = await apiRequest("/api/v1/auth/login", {
                method: "POST",
                body: {
                    email: document.getElementById("login-email").value.trim(),
                    password: document.getElementById("login-password").value,
                },
            });
            setToken(data.access_token);
            openPortal(data.user);
        } catch (err) {
            authMsg.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
        }
    };

    regForm.onsubmit = async (event) => {
        event.preventDefault();
        authMsg.innerHTML = "";
        try {
            await apiRequest("/api/v1/auth/register", {
                method: "POST",
                body: {
                    full_name: document.getElementById("reg-name").value.trim(),
                    email: document.getElementById("reg-email").value.trim(),
                    role: document.getElementById("reg-role").value,
                    password: document.getElementById("reg-password").value,
                },
            });
            tabLogin.click();
            authMsg.innerHTML = `<div class="alert alert-ok">Account created! Please sign in now.</div>`;
        } catch (err) {
            authMsg.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
        }
    };

    document.getElementById("logout-btn").onclick = () => {
        setToken("");
        showHomeScreen();
    };
    document.getElementById("modal-close").onclick = closeModal;
    document.getElementById("modal-backdrop").onclick = (event) => {
        if (event.target.id === "modal-backdrop") closeModal();
    };
}

async function initApp() {
    bindEvents();
    if (!getToken()) {
        showHomeScreen();
        return;
    }
    try {
        const user = await apiRequest("/api/v1/me");
        openPortal(user);
    } catch {
        setToken("");
        showHomeScreen();
    }
}

initApp();
