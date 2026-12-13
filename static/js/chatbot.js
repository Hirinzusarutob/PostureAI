(() => {
    "use strict";

    const root = document.getElementById("postureaiChatbot");
    if (!root) return;

    const panel = document.getElementById("chatbotPanel");
    const launcher = document.getElementById("chatbotLauncher");
    const closeButton = document.getElementById("chatbotClose");
    const clearButton = document.getElementById("chatbotClear");
    const messages = document.getElementById("chatbotMessages");
    const form = document.getElementById("chatbotForm");
    const input = document.getElementById("chatbotInput");
    const sendButton = document.getElementById("chatbotSend");
    const status = document.getElementById("chatbotStatus");
    const micButton = document.getElementById("chatbotMic");
    const speakButton = document.getElementById("chatbotSpeak");

    const messageUrl = root.dataset.messageUrl;
    const historyUrl = root.dataset.historyUrl;
    const csrfToken = root.dataset.csrfToken;

    let busy = false;
    let voiceRepliesEnabled = false;
    let recognition = null;

    function setStatus(message) {
        status.textContent = message || "";
    }

    function scrollToBottom() {
        messages.scrollTop = messages.scrollHeight;
    }

    function removeWelcome() {
        const welcome = messages.querySelector(".chatbot-welcome");
        if (welcome) welcome.remove();
    }

    function addMessage(role, content) {
        removeWelcome();

        const wrapper = document.createElement("div");
        wrapper.className = "chatbot-message " + (
            role === "user" ? "user" : "assistant"
        );

        const label = document.createElement("span");
        label.className = "chatbot-message-label";
        label.textContent = role === "user" ? "You" : "Coach Nova";

        const bubble = document.createElement("div");
        bubble.className = "chatbot-message-bubble";
        bubble.textContent = String(content ?? "");

        wrapper.append(label, bubble);
        messages.appendChild(wrapper);
        scrollToBottom();
    }

    function showTyping() {
        removeWelcome();

        const typing = document.createElement("div");
        typing.id = "chatbotTyping";
        typing.className = "chatbot-typing";
        typing.textContent = "Coach is thinking...";
        messages.appendChild(typing);
        scrollToBottom();
    }

    function hideTyping() {
        const typing = document.getElementById("chatbotTyping");
        if (typing) typing.remove();
    }

    function speak(text) {
        if (!voiceRepliesEnabled || !("speechSynthesis" in window)) return;

        window.speechSynthesis.cancel();

        const cleanText = String(text)
            .replace(/```[\s\S]*?```/g, " code block omitted ")
            .replace(/https?:\/\/\S+/g, " link ")
            .replace(/[#*_>`]/g, " ")
            .replace(/\s+/g, " ")
            .trim();

        if (!cleanText) return;

        const utterance = new SpeechSynthesisUtterance(cleanText);
        utterance.lang = "en-IN";
        utterance.rate = 1;
        window.speechSynthesis.speak(utterance);
    }

    async function loadHistory() {
        try {
            const response = await fetch(historyUrl, {
                method: "GET",
                credentials: "same-origin",
                headers: { "Accept": "application/json" }
            });

            if (!response.ok) {
                throw new Error("Unable to load chat history.");
            }

            const data = await response.json();
            const history = Array.isArray(data.history) ? data.history : [];

            if (history.length) {
                messages.replaceChildren();

                history.forEach(item => {
                    if (
                        item &&
                        (item.role === "user" || item.role === "assistant")
                    ) {
                        addMessage(item.role, item.message);
                    }
                });
            }
        } catch (error) {
            setStatus(error.message || "Chat history is unavailable.");
        }
    }

    async function sendMessage(rawMessage) {
        const message = String(rawMessage || "").trim();

        if (!message || busy) return;

        if (message.length > 1200) {
            setStatus("Please keep messages within 1200 characters.");
            return;
        }

        busy = true;
        sendButton.disabled = true;
        input.disabled = true;
        setStatus("");

        addMessage("user", message);
        showTyping();

        try {
            const response = await fetch(messageUrl, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "X-CSRFToken": csrfToken
                },
                body: JSON.stringify({ message })
            });

            const data = await response.json();

            if (!response.ok || data.status !== "success") {
                throw new Error(
                    data.message || "The AI coach could not respond."
                );
            }

            hideTyping();
            addMessage("assistant", data.reply);
            speak(data.reply);
        } catch (error) {
            hideTyping();
            setStatus(error.message || "Connection failed. Please try again.");
        } finally {
            busy = false;
            sendButton.disabled = false;
            input.disabled = false;
            input.focus();
        }
    }

    launcher.addEventListener("click", () => {
        const opening = panel.hidden;
        panel.hidden = !opening;
        launcher.setAttribute("aria-expanded", String(opening));

        if (opening) {
            input.focus();
            loadHistory();
        } else if ("speechSynthesis" in window) {
            window.speechSynthesis.cancel();
        }
    });

    closeButton.addEventListener("click", () => {
        panel.hidden = true;
        launcher.setAttribute("aria-expanded", "false");

        if ("speechSynthesis" in window) {
            window.speechSynthesis.cancel();
        }
    });

    form.addEventListener("submit", event => {
        event.preventDefault();

        const message = input.value;
        if (!message.trim()) return;

        input.value = "";
        sendMessage(message);
    });

    input.addEventListener("keydown", event => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            form.requestSubmit();
        }
    });

    document.querySelectorAll(
        "#postureaiChatbot [data-prompt]"
    ).forEach(button => {
        button.addEventListener("click", () => {
            sendMessage(button.dataset.prompt);
        });
    });

    clearButton.addEventListener("click", async () => {
        if (!window.confirm("Clear your chatbot conversation history?")) {
            return;
        }

        clearButton.disabled = true;
        setStatus("Clearing conversation...");

        try {
            const response = await fetch(historyUrl, {
                method: "DELETE",
                credentials: "same-origin",
                headers: {
                    "Accept": "application/json",
                    "X-CSRFToken": csrfToken
                }
            });

            const data = await response.json();

            if (!response.ok || data.status !== "success") {
                throw new Error(data.message || "Unable to clear history.");
            }

            messages.replaceChildren();

            const welcome = document.createElement("div");
            welcome.className = "chatbot-welcome";

            const icon = document.createElement("div");
            icon.className = "chatbot-welcome-icon";
            icon.textContent = "✦";

            const heading = document.createElement("strong");
            heading.textContent = "Conversation cleared.";

            const paragraph = document.createElement("p");
            paragraph.textContent = "Start a new conversation with your AI coach.";

            welcome.append(icon, heading, paragraph);
            messages.appendChild(welcome);

            setStatus("");
        } catch (error) {
            setStatus(error.message || "Unable to clear conversation.");
        } finally {
            clearButton.disabled = false;
        }
    });

    speakButton.addEventListener("click", () => {
        voiceRepliesEnabled = !voiceRepliesEnabled;
        speakButton.classList.toggle("active", voiceRepliesEnabled);
        speakButton.setAttribute(
            "aria-pressed",
            String(voiceRepliesEnabled)
        );

        speakButton.textContent = voiceRepliesEnabled ? "🔊" : "🔈";

        if (!voiceRepliesEnabled && "speechSynthesis" in window) {
            window.speechSynthesis.cancel();
        }

        setStatus(
            voiceRepliesEnabled
                ? "Voice replies enabled."
                : "Voice replies disabled."
        );
    });


    const SpeechRecognition =
        window.SpeechRecognition || window.webkitSpeechRecognition;

    let microphoneStarting = false;
    let recognitionActive = false;

    const microphoneErrors = {
        "not-allowed": "Microphone permission denied. Allow microphone access for localhost in Edge.",
        "service-not-allowed": "The browser speech recognition service is blocked.",
        "audio-capture": "No working microphone was detected. Check your Windows input device.",
        "network": "Speech recognition network service failed. Check your internet connection.",
        "no-speech": "No speech was detected. Please try speaking again.",
        "aborted": "Voice recognition was stopped.",
        "language-not-supported": "The selected recognition language is unavailable."
    };

    if (!window.isSecureContext) {
        micButton.disabled = true;
        micButton.title = "Microphone requires HTTPS or localhost.";
        setStatus("Microphone requires a secure browser connection.");
    } else if (!navigator.mediaDevices ||
               !navigator.mediaDevices.getUserMedia) {
        micButton.disabled = true;
        micButton.title = "This browser does not provide microphone access.";
        setStatus("Microphone access is unavailable in this browser.");
    } else if (SpeechRecognition) {
        recognition = new SpeechRecognition();
        recognition.lang = "en-IN";
        recognition.continuous = false;
        recognition.interimResults = true;
        recognition.maxAlternatives = 1;

        recognition.onstart = () => {
            recognitionActive = true;
            microphoneStarting = false;
            micButton.classList.add("active");
            micButton.setAttribute("aria-label", "Stop voice input");
            setStatus("Listening... Speak now.");
        };

        recognition.onresult = event => {
            let transcript = "";

            for (let i = event.resultIndex; i < event.results.length; i++) {
                transcript += event.results[i][0].transcript;
            }

            if (transcript.trim()) {
                input.value = transcript.trim();
                input.focus();
            }
        };

        recognition.onerror = event => {
            microphoneStarting = false;
            recognitionActive = false;
            micButton.classList.remove("active");

            setStatus(
                microphoneErrors[event.error] ||
                "Microphone error: " + event.error
            );
        };

        recognition.onend = () => {
            recognitionActive = false;
            microphoneStarting = false;
            micButton.classList.remove("active");
            micButton.setAttribute("aria-label", "Start voice input");
        };

        micButton.addEventListener("click", async () => {
            if (recognitionActive) {
                recognition.stop();
                setStatus("Voice recognition stopped.");
                return;
            }

            if (microphoneStarting) {
                setStatus("Waiting for microphone permission...");
                return;
            }

            microphoneStarting = true;
            micButton.disabled = true;
            setStatus("Requesting microphone permission...");

            let stream = null;

            try {
                stream = await navigator.mediaDevices.getUserMedia({
                    audio: {
                        echoCancellation: true,
                        noiseSuppression: true,
                        autoGainControl: true
                    }
                });

                stream.getTracks().forEach(track => track.stop());
                stream = null;

                setStatus("Microphone permission granted. Starting voice recognition...");

                recognition.start();

            } catch (error) {
                if (stream) {
                    stream.getTracks().forEach(track => track.stop());
                }

                microphoneStarting = false;

                const messages = {
                    "NotAllowedError": "Microphone access denied. Allow it in Edge site permissions and Windows privacy settings.",
                    "NotFoundError": "No microphone found. Connect or enable a microphone in Windows.",
                    "NotReadableError": "Microphone is busy or unavailable. Close other apps using it.",
                    "OverconstrainedError": "The selected microphone cannot satisfy the requested audio settings.",
                    "SecurityError": "The browser blocked microphone access. Use http://localhost:5000.",
                    "InvalidStateError": "Voice recognition is already running."
                };

                setStatus(
                    messages[error.name] ||
                    "Could not start microphone: " +
                    (error.message || error.name || "Unknown error")
                );

            } finally {
                micButton.disabled = false;
            }
        });

    } else {
        micButton.disabled = true;
        micButton.title = "Speech recognition is not supported by this browser.";
        setStatus("This browser does not support speech recognition. Try Microsoft Edge.");
    }

    loadHistory();
})();
