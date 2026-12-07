import React from "react";
import ReactDOM from "react-dom/client";
import "./index.css";
import App from "./App";
import { initialTheme } from "./components/ThemeToggle";

// Ustawione przed pierwszym renderem, żeby nie było mignięcia ciemnego tła
document.documentElement.dataset.theme = initialTheme();

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
