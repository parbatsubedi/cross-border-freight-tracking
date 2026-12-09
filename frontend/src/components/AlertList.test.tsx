import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { S } from "@/lib/api/client";
import { DICTS, I18nProvider } from "@/lib/i18n";
import { AlertList, alertSummary } from "./AlertList";

const alert = (event_type: S["AlertEventRead"]["event_type"], details: Record<string, unknown>): S["AlertEventRead"] => ({
  event_id: crypto.randomUUID(),
  shipment_id: "11111111-1111-1111-1111-111111111111",
  geofence_id: null,
  event_type,
  occurred_at: "2026-03-05T10:00:00Z",
  details,
  location: null,
} as unknown as S["AlertEventRead"]);

describe("alertSummary", () => {
  it.each([
    [alert("ENTER_PORT", { geofence_name: "Rasuwagadhi Dry Port" }), "Rasuwagadhi Dry Port"],
    [alert("LONG_STOP_ANOMALY", { stop_minutes: 150 }), "2.5 h"],
    [alert("ROUTE_DEVIATION", { route_offset_m: 812.4 }), "812 m"],
    [alert("TEMPERATURE_EXCURSION", { temperature_c: 11.5 }), "11.5 °C"],
    [alert("HUMIDITY_EXCURSION", { humidity_pct: 88 }), "88 %"],
    [alert("LONG_STOP_ANOMALY", { trigger: "isolation_forest" }), "Isolation Forest"],
  ])("summarises %#", (a, expected) => {
    expect(alertSummary(a, "en-GB")).toBe(expected);
  });

  it("ignores humidity on non-humidity alerts and joins several facts", () => {
    const a = alert("TEMPERATURE_EXCURSION", { geofence_name: "Chobhar", temperature_c: 9, humidity_pct: 50 });
    expect(alertSummary(a, "en-GB")).toBe("Chobhar · 9 °C");
  });
});

describe("AlertList", () => {
  const wrap = (ui: React.ReactNode) => render(<I18nProvider userLang="en">{ui}</I18nProvider>);

  it("shows an empty state", () => {
    wrap(<AlertList alerts={[]} />);
    expect(screen.getByText(DICTS.en["common.noData"])).toBeInTheDocument();
  });

  it("renders a labelled badge per alert and optional shipment links", () => {
    wrap(<AlertList alerts={[alert("TAMPER_ALERT", {}), alert("EXIT_CUSTOMS", { geofence_name: "Tatopani" })]} linkShipment />);
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText("Container door opened")).toBeInTheDocument();
    expect(screen.getByText("Cleared customs")).toBeInTheDocument();
    const links = screen.getAllByRole("link");
    expect(links[0]).toHaveAttribute("href", "/shipments/11111111-1111-1111-1111-111111111111");
  });
});
