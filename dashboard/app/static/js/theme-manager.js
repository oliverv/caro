/**
 * Theme Manager
 * Manages light/dark theme switching and persistence
 */

class ThemeManager {
  constructor() {
    this.STORAGE_KEY = "carolina-theme";
    this.LIGHT = "light";
    this.DARK = "dark";
    this.SYSTEM = "system";
    this.init();
  }

  init() {
    // Load saved theme or use system preference
    const saved = localStorage.getItem(this.STORAGE_KEY);
    const theme = saved || this.getSystemPreference();
    this.setTheme(theme);

    // Listen for system theme changes
    if (window.matchMedia) {
      window
        .matchMedia("(prefers-color-scheme: dark)")
        .addEventListener("change", (e) => {
          if (localStorage.getItem(this.STORAGE_KEY) === this.SYSTEM) {
            this.applyTheme(e.matches ? this.DARK : this.LIGHT);
          }
        });
    }

    // Listen for theme change events (from other tabs)
    window.addEventListener("storage", (e) => {
      if (e.key === this.STORAGE_KEY) {
        this.setTheme(e.newValue || this.getSystemPreference());
      }
    });
  }

  getSystemPreference() {
    if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
      return this.DARK;
    }
    return this.LIGHT;
  }

  setTheme(theme) {
    // Normalize system theme
    if (theme === this.SYSTEM) {
      theme = this.getSystemPreference();
    }

    // Store preference
    localStorage.setItem(this.STORAGE_KEY, theme);

    // Apply theme to DOM
    this.applyTheme(theme);

    // Notify server (async, non-blocking)
    this.saveToServer(theme);

    // Dispatch event for other components
    window.dispatchEvent(
      new CustomEvent("themechange", { detail: { theme } })
    );
  }

  applyTheme(theme) {
    const html = document.documentElement;
    if (theme === this.DARK) {
      html.classList.add("dark");
    } else {
      html.classList.remove("dark");
    }
  }

  getCurrentTheme() {
    const html = document.documentElement;
    return html.classList.contains("dark") ? this.DARK : this.LIGHT;
  }

  async saveToServer(theme) {
    try {
      await fetch("/api/preferences/theme", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ theme }),
      });
    } catch (e) {
      // Fail silently if server unavailable
      console.warn("Could not save theme preference:", e);
    }
  }

  toggle() {
    const current = this.getCurrentTheme();
    this.setTheme(current === this.LIGHT ? this.DARK : this.LIGHT);
  }
}

// Initialize globally
window.themeManager = new ThemeManager();
