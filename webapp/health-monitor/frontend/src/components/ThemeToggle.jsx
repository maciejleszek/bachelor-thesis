import { useEffect, useState } from "react";

const KEY = "theme";

// Motyw zapamiętany w przeglądarce, a przy pierwszym wejściu — zgodny z ustawieniem systemu
export function initialTheme() {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch {}
  return window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

export default function ThemeToggle() {
  const [theme, setTheme] = useState(initialTheme);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem(KEY, theme); } catch {}
  }, [theme]);

  const next = theme === "light" ? "dark" : "light";
  return (
    <button className="theme-toggle" onClick={() => setTheme(next)}
      title={next === "light" ? "Jasny motyw" : "Ciemny motyw"} aria-label="Przełącz motyw">
      {theme === "light" ? "🌙" : "☀️"}
    </button>
  );
}
