import { render, screen } from "@testing-library/react";
import MetricCard from "./MetricCard";

test("pokazuje wartość z jednostką i podpisem", () => {
  render(<MetricCard icon="❤️" label="Tętno śr." value="68" unit="bpm" sub="Spocz. 59 bpm" />);
  expect(screen.getByText("Tętno śr.")).toBeInTheDocument();
  expect(screen.getByText("68")).toBeInTheDocument();
  expect(screen.getByText("bpm")).toBeInTheDocument();
  expect(screen.getByText("Spocz. 59 bpm")).toBeInTheDocument();
});

test("bez wartości pokazuje kreskę i nie pokazuje jednostki", () => {
  render(<MetricCard icon="🩺" label="Ciśnienie" value={null} unit="mmHg" />);
  expect(screen.getByText("—")).toBeInTheDocument();
  expect(screen.queryByText("mmHg")).not.toBeInTheDocument();
});
