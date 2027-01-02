
// TransitOS Driver AI Assistant Widget

function initDriverAssistantWidget() {

    const fab = document.getElementById("chat-fab");
    const panel = document.getElementById("chat-panel");
    const closeBtn = document.getElementById("chat-close");
    const messagesBox = document.getElementById("chat-messages");
    const form = document.getElementById("chat-form");
    const input = document.getElementById("chat-input");

    console.log("TransitOS Driver AI initializing...");

    if (!fab || !panel || !closeBtn ||
        !messagesBox || !form || !input) {

        console.error("Driver chatbot HTML elements not found!");
        return;
    }

    console.log("Driver AI Assistant initialized successfully!");

    function escapeHtml(value) {

        return String(value).replace(/[&<>"']/g, function (char) {

            return {
                "&": "&amp;",
                "<": "&lt;",
                ">": "&gt;",
                '"': "&quot;",
                "'": "&#039;"
            }[char];

        });
    }

    function appendMessage(role, text) {

        const bubble = document.createElement("div");

        bubble.className = `chat-msg ${role}`;

        bubble.innerHTML = escapeHtml(text)
            .replaceAll("\n", "<br>");

        messagesBox.appendChild(bubble);

        messagesBox.scrollTop = messagesBox.scrollHeight;

        return bubble;
    }

    async function sendQuestion(text) {

        const clean = text.trim();

        if (!clean) return;

        appendMessage("user", clean);

        input.value = "";

        const pending = appendMessage(
            "bot",
            "Checking your driver information..."
        );

        try {

            const response = await fetch(
                "/driver/api/v1/driver-assistant/ask",
                {
                    method: "POST",

                    headers: {
                        "Content-Type": "application/json"
                    },

                    body: JSON.stringify({
                        question: clean
                    })
                }
            );

            const data = await response.json();

            if (!response.ok) {

                throw new Error(
                    data.error || "Unable to get an answer."
                );
            }

            pending.innerHTML = escapeHtml(data.answer)
                .replaceAll("\n", "<br>");

        } catch (error) {

            console.error("Driver AI API error:", error);

            pending.textContent = error.message;
        }

        messagesBox.scrollTop = messagesBox.scrollHeight;
    }

    // Open and close chatbot

    fab.addEventListener("click", function () {

        panel.classList.toggle("hidden");

        if (!panel.classList.contains("hidden")) {
            input.focus();
        }

    });

    closeBtn.addEventListener("click", function () {

        panel.classList.add("hidden");

    });

    // Suggested questions

    document.querySelectorAll(".portal-chip")
        .forEach(function (chip) {

            chip.addEventListener("click", function () {

                sendQuestion(
                    chip.dataset.q || chip.textContent
                );

            });

        });

    // Send question

    form.addEventListener("submit", function (event) {

        event.preventDefault();

        sendQuestion(input.value);

    });
}


// Initialize after HTML loads

if (document.readyState === "loading") {

    document.addEventListener(
        "DOMContentLoaded",
        initDriverAssistantWidget
    );

} else {

    initDriverAssistantWidget();

}
