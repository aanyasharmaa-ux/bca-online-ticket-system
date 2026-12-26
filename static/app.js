// Main TransitOS entry script: login/register, session restore, and role-based sidebar routing.
// Used by static/index.html.

let currentUser = null;
let activeTabKey = "";

const ADMIN_TABS = [
    { key: "dashboard", label: "Dashboard", sub: "Live fleet, route, and trip overview", render: renderAdminDashboard },
    { key: "trips", label: "Trips & Schedules", sub: "Assign and reassign conductors at runtime", render: renderAdminTrips },
    { key: "buses", label: "Buses", sub: "Manage buses, categories, and amenities", render: renderAdminBuses },
    { key: "routes", label: "Routes & Stops", sub: "Edit routes, stops, timings, and fares", render: renderAdminRoutes },
    { key: "users", label: "Conductors & Users", sub: "View 50+ conductors, add staff, and block users", render: renderAdminUsers },
    { key: "passes", label: "Bus Passes", sub: "Approve pass applications and manage passes", render: renderAdminPasses },
    { key: "reports", label: "Reports", sub: "Trip occupancy and CSV bookings export", render: renderAdminReports },
];

const PASSENGER_TABS = [
    { key: "search", label: "Search & Book", sub: "Find routes, check fares, and select seats", render: renderPassengerSearch },
    { key: "bookings", label: "My Bookings", sub: "View ticket QR codes or cancel bookings", render: renderPassengerBookings },
    { key: "passes", label: "Bus Passes", sub: "Apply for monthly, college, or green passes", render: renderPassengerPasses },
];

function getTabsForRole(role) {
    if (role === "admin") return ADMIN_TABS;
    if (role === "passenger" || role === "student") return PASSENGER_TABS;
    return [];
}

function switchView(tabKey) {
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

function showAuthScreen(messageHtml = "") {
    currentUser = null;
    document.getElementById("shell-screen").classList.add("hidden");
    document.getElementById("auth-screen").classList.remove("hidden");
    document.getElementById("auth-message").innerHTML = messageHtml;
}

function bindAuthEvents() {
    const tabLogin = document.getElementById("tab-login");
    const tabReg = document.getElementById("tab-register");
    const loginForm = document.getElementById("login-form");
    const regForm = document.getElementById("register-form");
    const authMsg = document.getElementById("auth-message");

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
        showAuthScreen();
    };
    document.getElementById("modal-close").onclick = closeModal;
    document.getElementById("modal-backdrop").onclick = (event) => {
        if (event.target.id === "modal-backdrop") closeModal();
    };
}

async function initApp() {
    bindAuthEvents();
    if (!getToken()) {
        showAuthScreen();
        return;
    }
    try {
        const user = await apiRequest("/api/v1/me");
        openPortal(user);
    } catch {
        setToken("");
        showAuthScreen();
    }
}

initApp();
