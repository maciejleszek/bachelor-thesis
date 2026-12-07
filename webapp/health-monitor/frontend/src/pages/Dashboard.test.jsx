import { render, screen } from "@testing-library/react";
import Dashboard from "./Dashboard";
import { api } from "../api";

jest.mock("../api", () => ({ api: { getSummary: jest.fn() } }));

test("karty pokazują ostatnią dostępną wartość każdego parametru z tygodnia", async () => {
  api.getSummary.mockResolvedValue({
    metrics: [
      // najnowszy dzień ma tylko HRV — pozostałe karty biorą wartości z dnia wcześniej
      { date: "2026-02-26", source: "garmin", hrv: 71, avg_hr: null, spo2: null, steps: null },
      { date: "2026-02-25", source: "garmin", hrv: 65, avg_hr: 67, resting_hr: 48, spo2: 94, steps: 8123 },
    ],
    surveys: [{ date: "2026-02-26", vas_stress: 56, sam_valence: 6 }],
    blood_pressure: [{ measured_at: "2026-02-26T07:01:00Z", sys: 128, dia: 69 }],
  });
  render(<Dashboard />);

  expect(await screen.findByText("71.0")).toBeInTheDocument();   // HRV z 26.02
  expect(screen.getByText("67")).toBeInTheDocument();             // tętno z 25.02
  expect(screen.getByText("94.0")).toBeInTheDocument();
  expect(screen.getByText("128/69")).toBeInTheDocument();
  expect(screen.getByText("56")).toBeInTheDocument();
  expect(screen.getByText("Nastrój 6/9")).toBeInTheDocument();
});

test("bez danych pokazuje komunikat zamiast wykresów", async () => {
  api.getSummary.mockResolvedValue({ metrics: [], surveys: [], blood_pressure: [] });
  render(<Dashboard />);
  expect(await screen.findByText(/brak danych/i)).toBeInTheDocument();
});
