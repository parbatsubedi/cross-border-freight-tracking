import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { SimulationProgress, type Simulation } from "./DemoSimulator";

const run = (over: Partial<Simulation> = {}): Simulation => ({
  shipment_id: "11111111-1111-1111-1111-111111111111",
  tracking_code: "NPL-CN-2026",
  device_identifier: "TEST-PHONE-01",
  mode: "live",
  state: "running",
  fixes_sent: 30,
  fixes_total: 120,
  progress_pct: 25,
  speedup: 96.4,
  simulated_hours: 8,
  started_at: "2026-12-11T08:00:00Z",
  ends_at: "2026-12-11T08:04:00Z",
  finished_at: null,
  shipment_status: "AT_CUSTOMS",
  remaining_distance_km: 61.5,
  alerts: {},
  error: null,
  ...over,
});

const wrap = (r: Simulation) => render(<I18nProvider userLang="en"><SimulationProgress run={r} /></I18nProvider>);

describe("SimulationProgress", () => {
  it("shows state, progress and time compression of a running trip", () => {
    wrap(run());
    expect(screen.getByText(/Truck driving · At customs/)).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "25");
    expect(screen.getByText(/30\/120 fixes sent · 8 simulated hours, shown at 96×/)).toBeInTheDocument();
    expect(screen.getByText(/Arrives about/)).toBeInTheDocument();
    expect(screen.queryByText("Alerts raised")).not.toBeInTheDocument();
  });

  it("lists raised alerts with counts and hides the arrival time once finished", () => {
    wrap(run({ state: "finished", progress_pct: 100, shipment_status: "DELIVERED",
               alerts: { ROUTE_DEVIATION: 1, ENTER_PORT: 2 } }));
    expect(screen.getByText(/Trip finished · Delivered/)).toBeInTheDocument();
    expect(screen.getByText("Route deviation")).toBeInTheDocument();
    expect(screen.getByText("Entered dry port / customs ×2")).toBeInTheDocument();
    expect(screen.queryByText(/Arrives about/)).not.toBeInTheDocument();
  });

  it("shows errors of failed runs and omits live-only facts for past trips", () => {
    wrap(run({ state: "failed", mode: "history", error: "Device 'X' is not registered" }));
    expect(screen.getByText(/Simulation failed/)).toBeInTheDocument();
    expect(screen.getByText("Device 'X' is not registered")).toBeInTheDocument();
    expect(screen.queryByText(/shown at/)).not.toBeInTheDocument();
  });
});
