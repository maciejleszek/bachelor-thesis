import { render, screen, fireEvent } from "@testing-library/react";
import ThemeToggle, { initialTheme } from "./ThemeToggle";

beforeEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

test("bez zapisanego wyboru używa ciemnego motywu, gdy system nie preferuje jasnego", () => {
  expect(initialTheme()).toBe("dark");
});

test("zapamiętany wybór ma pierwszeństwo przed ustawieniem systemu", () => {
  localStorage.setItem("theme", "light");
  expect(initialTheme()).toBe("light");
});

test("kliknięcie przełącza motyw i zapisuje go w przeglądarce", () => {
  render(<ThemeToggle />);
  expect(document.documentElement.dataset.theme).toBe("dark");

  fireEvent.click(screen.getByRole("button", { name: "Przełącz motyw" }));
  expect(document.documentElement.dataset.theme).toBe("light");
  expect(localStorage.getItem("theme")).toBe("light");

  fireEvent.click(screen.getByRole("button", { name: "Przełącz motyw" }));
  expect(document.documentElement.dataset.theme).toBe("dark");
});
