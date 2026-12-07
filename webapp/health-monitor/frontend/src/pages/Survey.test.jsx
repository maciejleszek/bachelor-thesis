import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import Survey from "./Survey";
import { api } from "../api";

jest.mock("../api", () => ({ api: { postSurvey: jest.fn(() => Promise.resolve({ id: 1 })) } }));

beforeEach(() => api.postSurvey.mockClear());

function pickSam(rowIndex, value) {
  const row = document.querySelectorAll(".sam-row")[rowIndex];
  const button = [...row.querySelectorAll(".sam-btn")].find(b => b.textContent.endsWith(String(value)));
  fireEvent.click(button);
}

test("formularz wysyła trzy wymiary SAM, VAS i notatkę", async () => {
  render(<Survey />);
  pickSam(0, 6);
  pickSam(1, 4);
  pickSam(2, 8);
  fireEvent.change(document.querySelector("input[type=range]"), { target: { value: "35" } });
  fireEvent.change(screen.getByPlaceholderText(/co się działo/i), { target: { value: "trening" } });
  fireEvent.click(screen.getByRole("button", { name: /zapisz ankietę/i }));

  await waitFor(() => expect(api.postSurvey).toHaveBeenCalledTimes(1));
  expect(api.postSurvey).toHaveBeenCalledWith(expect.objectContaining({
    sam_valence: 6, sam_arousal: 4, sam_dominance: 8, vas_stress: 35, notes: "trening",
  }));
  expect(await screen.findByText(/ankieta zapisana/i)).toBeInTheDocument();
});

test("bez wszystkich skal SAM ankieta nie jest wysyłana", async () => {
  render(<Survey />);
  pickSam(0, 6);
  fireEvent.click(screen.getByRole("button", { name: /zapisz ankietę/i }));
  expect(await screen.findByText(/wypełnij wszystkie skale SAM/i)).toBeInTheDocument();
  expect(api.postSurvey).not.toHaveBeenCalled();
});
