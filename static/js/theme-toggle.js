(function () {
    "use strict";

    const KEY = "postureai-theme";
    const root = document.documentElement;

    function getTheme() {
        try {
            const saved = localStorage.getItem(KEY);
            return saved === "dark" ? "dark" : "light";
        } catch (_) {
            return "light";
        }
    }

    function applyTheme(theme) {
        const selected = theme === "dark" ? "dark" : "light";
        root.setAttribute("data-theme", selected);

        try {
            localStorage.setItem(KEY, selected);
        } catch (_) {}

        document.querySelectorAll(".theme-toggle button").forEach(button => {
            button.setAttribute(
                "aria-pressed",
                button.dataset.themeChoice === selected ? "true" : "false"
            );
        });
    }

    function createControl() {
        if (document.querySelector(".theme-toggle")) return;

        const wrapper = document.createElement("div");
        wrapper.className = "theme-toggle";
        wrapper.setAttribute("role", "group");
        wrapper.setAttribute("aria-label", "Choose theme");

        const light = document.createElement("button");
        light.type = "button";
        light.textContent = "☀ Light";
        light.dataset.themeChoice = "light";
        light.setAttribute("aria-label", "Use light theme");

        const dark = document.createElement("button");
        dark.type = "button";
        dark.textContent = "☾ Dark";
        dark.dataset.themeChoice = "dark";
        dark.setAttribute("aria-label", "Use dark theme");

        light.addEventListener("click", () => applyTheme("light"));
        dark.addEventListener("click", () => applyTheme("dark"));

        wrapper.append(light, dark);
        document.body.appendChild(wrapper);
        applyTheme(getTheme());
    }

    applyTheme(getTheme());

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", createControl, { once: true });
    } else {
        createControl();
    }
})();
