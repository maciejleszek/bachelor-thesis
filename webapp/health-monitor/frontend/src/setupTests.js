// Konfiguracja Jest dla testów komponentów (uruchamiana automatycznie przez react-scripts)
import "@testing-library/jest-dom";

// jsdom nie ma ResizeObserver, z którego korzysta ResponsiveContainer z Recharts
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
window.ResizeObserver = window.ResizeObserver || ResizeObserverStub;

// jsdom nie ma też matchMedia (ThemeToggle sprawdza preferencję systemu)
window.matchMedia = window.matchMedia || (query => ({
  matches: false,
  media: query,
  addEventListener() {},
  removeEventListener() {},
}));
