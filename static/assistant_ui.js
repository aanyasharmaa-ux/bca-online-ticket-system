// Shared Ask TransitOS AI chat helper for both the main page card and portal floating widget.
// Calls POST /api/v1/assistant/ask with the visitor's question.

function bindChatBox({ messagesId, formId, inputId, chipSelector }) {
    const messagesBox = document.getElementById(messagesId);
    const form = document.getElementById(formId);
    const input = document.getElementById(inputId);
    if (!messagesBox || !form || !input) return;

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

    document.querySelectorAll(chipSelector).forEach((chip) => {
        chip.onclick = () => sendQuestion(chip.dataset.q || chip.textContent);
    });

    form.onsubmit = (event) => {
        event.preventDefault();
        sendQuestion(input.value);
    };
}

function initAssistantWidget() {
    bindChatBox({
        messagesId: "landing-chat-messages",
        formId: "landing-chat-form",
        inputId: "landing-chat-input",
        chipSelector: ".landing-chip",
    });
    bindChatBox({
        messagesId: "chat-messages",
        formId: "chat-form",
        inputId: "chat-input",
        chipSelector: ".portal-chip",
    });

    const fab = document.getElementById("chat-fab");
    const panel = document.getElementById("chat-panel");
    const closeBtn = document.getElementById("chat-close");
    if (!fab || !panel || !closeBtn) return;

    fab.onclick = () => {
        panel.classList.toggle("hidden");
        if (!panel.classList.contains("hidden")) {
            document.getElementById("chat-input")?.focus();
        }
    };
    closeBtn.onclick = () => panel.classList.add("hidden");
}

initAssistantWidget();
