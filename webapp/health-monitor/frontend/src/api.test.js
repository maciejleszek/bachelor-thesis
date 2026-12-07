import { api } from "./api";

beforeEach(() => {
  global.fetch = jest.fn(() => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve([]) }));
});

test("żądania idą pod względny adres /api z parametrami w zapytaniu", async () => {
  await api.getSummary({ end: "2026-02-26" });
  expect(fetch).toHaveBeenCalledWith("/api/summary?end=2026-02-26", expect.any(Object));

  await api.getEnvironment({ night: "2026-02-25" });
  expect(fetch).toHaveBeenLastCalledWith("/api/environment?night=2026-02-25", expect.any(Object));
});

test("POST wysyła ciało JSON", async () => {
  await api.postSurvey({ vas_stress: 35 });
  const [url, opts] = fetch.mock.calls[0];
  expect(url).toBe("/api/surveys");
  expect(opts.method).toBe("POST");
  expect(JSON.parse(opts.body)).toEqual({ vas_stress: 35 });
});

test("odpowiedź z błędem HTTP kończy się wyjątkiem", async () => {
  fetch.mockImplementationOnce(() => Promise.resolve({ ok: false, status: 422 }));
  await expect(api.postSurvey({ vas_stress: 150 })).rejects.toThrow("HTTP 422");
});

test("204 No Content zwraca null", async () => {
  fetch.mockImplementationOnce(() => Promise.resolve({ ok: true, status: 204 }));
  await expect(api.deleteSurvey(1)).resolves.toBeNull();
});
