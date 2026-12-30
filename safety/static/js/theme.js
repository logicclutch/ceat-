// The theme switch: Normal, Blend or Dark. It is in the top bar and in the + menu.
// The choice is kept in this browser. Charts listen for "themechange" to draw again.

const THEMES = ["normal", "blend", "dark"];

export function startTheme() {
  for (const button of document.querySelectorAll("[data-theme-choice]")) {
    button.addEventListener("click", () => useTheme(button.dataset.themeChoice));
  }
  showChoice(document.documentElement.dataset.theme || "normal");
}

function useTheme(theme) {
  if (!THEMES.includes(theme)) return;
  const page = document.documentElement;
  if (theme === "normal") {
    delete page.dataset.theme;
    localStorage.removeItem("theme");
  } else {
    page.dataset.theme = theme;
    localStorage.setItem("theme", theme);
  }
  showChoice(theme);
  document.dispatchEvent(new Event("themechange"));
}

// Both switches show the same choice.
function showChoice(theme) {
  for (const button of document.querySelectorAll("[data-theme-choice]")) {
    button.setAttribute("aria-pressed", String(button.dataset.themeChoice === theme));
  }
}
