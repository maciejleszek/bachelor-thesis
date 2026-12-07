import { render, screen } from "@testing-library/react";
import Environment, { buildChartData } from "./Environment";
import { api } from "../api";

jest.mock("../api", () => ({
  api: {
    getEnvironment: jest.fn(),
    getEnvironmentLatest: jest.fn(),
    getEnvironmentNightly: jest.fn(),
  },
}));

const reading = (ts, t = 20.5) => ({ sensor: "bme280", ts, temperature: t, humidity: 40, pressure: 1000 });

test("przerwa w odczytach dłuższa niż 5 min urywa linię wykresu", () => {
  const data = buildChartData([
    reading("2026-02-17T20:38:00Z"),
    reading("2026-02-17T20:39:00Z"),
    reading("2026-02-18T07:25:00Z"),   // ok. 10,5 h przerwy
  ]);
  expect(data).toHaveLength(4);
  expect(data[2].Temperatura).toBeNull();
  expect(data[3].Temperatura).toBe(20.5);
});

test("ciągłe odczyty nie dostają pustych punktów, a NULL z bazy zostaje brakiem", () => {
  const data = buildChartData([
    reading("2026-02-17T20:38:00Z"),
    { ...reading("2026-02-17T20:39:00Z"), temperature: null },
  ]);
  expect(data).toHaveLength(2);
  expect(data[1].Temperatura).toBeNull();
});

test("bez odczytów pokazuje instrukcję uruchomienia usługi sensors", async () => {
  api.getEnvironmentLatest.mockResolvedValue(null);
  api.getEnvironmentNightly.mockResolvedValue([]);
  api.getEnvironment.mockResolvedValue({ night: null, readings: [] });
  render(<Environment />);
  expect(await screen.findByText(/brak odczytów z czujnika BME280/i)).toBeInTheDocument();
});

test("karty pokazują ostatni odczyt, a wybrana noc swoje agregaty", async () => {
  api.getEnvironmentLatest.mockResolvedValue(reading("2026-02-25T11:00:00Z", 21.9));
  api.getEnvironmentNightly.mockResolvedValue([
    { date: "2026-02-25", temp_mean: "20.5", temp_min: "20.1", temp_max: "21.1", rh_mean: "39.0", p_mean: "1004.0" },
  ]);
  api.getEnvironment.mockResolvedValue({
    night: "2026-02-25", night_start: "2026-02-24T22:00:00Z", night_end: "2026-02-25T06:00:00Z",
    readings: [reading("2026-02-24T22:00:00Z"), reading("2026-02-24T22:01:00Z")],
  });
  render(<Environment />);
  expect(await screen.findByText("21.9")).toBeInTheDocument();
  expect(screen.getByText("20.5")).toBeInTheDocument();
  expect(screen.getByText("min 20.1 · maks 21.1")).toBeInTheDocument();
});
