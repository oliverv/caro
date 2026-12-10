/**
 * Language Manager
 * Manages UI language switching and translations
 */

class LanguageManager {
  constructor(translations = {}) {
    this.STORAGE_KEY = "carolina-language";
    this.DEFAULT_LANGUAGE = "es";
    this.SUPPORTED_LANGUAGES = ["es", "en"];
    this.translations = translations;
    this.currentLanguage = this.loadLanguage();
    this.init();
  }

  init() {
    // Set initial language
    this.setLanguage(this.currentLanguage);

    // Listen for language change events (from other tabs)
    window.addEventListener("storage", (e) => {
      if (e.key === this.STORAGE_KEY && e.newValue) {
        this.setLanguage(e.newValue);
      }
    });
  }

  loadLanguage() {
    const saved = localStorage.getItem(this.STORAGE_KEY);
    if (saved && this.SUPPORTED_LANGUAGES.includes(saved)) {
      return saved;
    }

    // Try browser language
    const browserLang = navigator.language?.split("-")[0];
    if (browserLang && this.SUPPORTED_LANGUAGES.includes(browserLang)) {
      return browserLang;
    }

    return this.DEFAULT_LANGUAGE;
  }

  setLanguage(language) {
    if (!this.SUPPORTED_LANGUAGES.includes(language)) {
      language = this.DEFAULT_LANGUAGE;
    }

    this.currentLanguage = language;
    localStorage.setItem(this.STORAGE_KEY, language);

    // Update HTML lang attribute
    document.documentElement.lang = language;

    // Update dir for RTL languages if needed in future
    document.documentElement.dir = "ltr";

    // Notify server (async, non-blocking)
    this.saveToServer(language);

    // Dispatch event for other components
    window.dispatchEvent(
      new CustomEvent("languagechange", { detail: { language } })
    );

    // Trigger re-render if framework available
    if (window.Alpine) {
      window.Alpine.store("language", language);
    }
  }

  t(key, vars = {}) {
    const translations = this.translations[this.currentLanguage] || {};
    let text = translations[key] || key;

    // Simple variable interpolation: {{varName}} -> value
    for (const [k, v] of Object.entries(vars)) {
      text = text.replace(new RegExp(`{{${k}}}`, "g"), v);
    }

    return text;
  }

  async saveToServer(language) {
    try {
      await fetch("/api/preferences/language", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ language }),
      });
    } catch (e) {
      console.warn("Could not save language preference:", e);
    }
  }

  toggle() {
    const next =
      this.currentLanguage === "es" ? "en" : "es";
    this.setLanguage(next);
  }

  getCurrentLanguage() {
    return this.currentLanguage;
  }

  getAvailableLanguages() {
    return this.SUPPORTED_LANGUAGES;
  }
}

// Initialize globally (requires translations to be injected from server)
window.languageManager = new LanguageManager(window.translations || {});

// Alpine.js plugin for translations
if (window.Alpine) {
  window.Alpine.magic("t", () => (key, vars) => window.languageManager.t(key, vars));
}
