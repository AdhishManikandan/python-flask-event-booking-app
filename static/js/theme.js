// Dark mode switch using Bootstrap 5.3's built-in data-bs-theme attribute.
// Stores the user's choice in localStorage so it persists across pages.

(function () {
    const toggleSwitch = document.getElementById("theme-toggle");
    if (!toggleSwitch) {
        return;
    }

    function applyTheme(theme) {
        const isDark = theme === "dark";
        document.documentElement.setAttribute("data-bs-theme", theme);
        toggleSwitch.checked = isDark;
        toggleSwitch.setAttribute(
            "title",
            isDark ? "Switch to light mode" : "Switch to dark mode"
        );
    }

    const currentTheme =
        document.documentElement.getAttribute("data-bs-theme") || "light";
    applyTheme(currentTheme);

    toggleSwitch.addEventListener("change", function () {
        const nextTheme = toggleSwitch.checked ? "dark" : "light";
        try {
            localStorage.setItem("theme", nextTheme);
        } catch (e) {
            // Theme still switches for the current page if storage is unavailable
        }
        applyTheme(nextTheme);
    });
})();
