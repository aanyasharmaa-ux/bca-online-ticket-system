// Floating Ask TransitOS AI help widget shown after sign-in inside Admin & Passenger portals.
// Calls POST /api/v1/assistant/ask with the user's question.

function initAssistantWidget() {
    const fab = document.getElementById("chat-fab");
    const panel = document.getElementById("chat-panel");
    const closeBtn = document.getElementById("chat-close");
    const messagesBox = document.getElementById("chat-messages");
    const form = document.getElementById("chat-form");
    const input = document.getElementById("chat-input");
    if (!fab || !panel || !closeBtn || !messagesBox || !form || !input) return;

    function appendMessage(role, text) {
        const bubble = document.createElement("div");
        bubble.className = `chat-msg ${role}`;
        bubble.innerHTML = escapeHtml(text).replaceAll("\n", "<br>");
        messagesBox.appendChild(bubble);
        messagesBox.scrollTop = messagesBox.scrollHeight;
        return bubble;
    }

    async function sendQuestion(text) {
        const clean = text.trim();
        if (!clean) return;
        appendMessage("user", clean);
        input.value = "";
        const pending = appendMessage("bot", "Checking live TransitOS info...");
        try {
            const data = await apiRequest("/api/v1/assistant/ask", {
                method: "POST",
                body: { question: clean },
            });
            pending.innerHTML = escapeHtml(data.answer).replaceAll("\n", "<br>");
        } catch (err) {
            pending.innerHTML = escapeHtml(err.message);
        }
        messagesBox.scrollTop = messagesBox.scrollHeight;
    }

    fab.onclick = () => {
        panel.classList.toggle("hidden");
        if (!panel.classList.contains("hidden")) {
            input.focus();
        }
    };
    closeBtn.onclick = () => panel.classList.add("hidden");

    document.querySelectorAll(".portal-chip").forEach((chip) => {
        chip.onclick = () => sendQuestion(chip.dataset.q || chip.textContent);
    });

    form.onsubmit = (event) => {
        event.preventDefault();
        sendQuestion(input.value);
    };
}

initAssistantWidget();
