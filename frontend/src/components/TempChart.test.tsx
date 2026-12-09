import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TempChart, type TempPoint } from "./TempChart";

const series = (values: number[]): TempPoint[] =>
  values.map((v, i) => ({ t: new Date(Date.UTC(2026, 2, 5, 10, i * 10)).toISOString(), v }));

describe("TempChart", () => {
  it("renders nothing with fewer than two readings", () => {
    const { container } = render(<TempChart points={series([4])} min={2} max={8} locale="en-GB" label="Temp" />);
    expect(container).toBeEmptyDOMElement();
  });

  it("draws one 2px series line, the allowed band and a marker per excursion", () => {
    const { container } = render(<TempChart points={series([4, 5, 9.5, 6, 1.2])} min={2} max={8} locale="en-GB" label="Temp" />);
    const svg = screen.getByRole("img", { name: "Temp" });
    const line = svg.querySelector('path[stroke="var(--viz-series-1)"]')!;
    expect(line).toHaveAttribute("stroke-width", "2");
    expect(line.getAttribute("d")!.match(/[ML]/g)).toHaveLength(5);
    expect(svg.querySelector('rect[fill="var(--viz-band)"]')).not.toBeNull();
    expect(container.querySelectorAll('circle[fill="var(--status-critical)"]')).toHaveLength(2);
  });

  it("labels out-of-range readings with an icon in the table view, not colour alone", () => {
    render(<TempChart points={series([4, 9.5])} min={2} max={8} locale="en-GB" label="Temp" />);
    const cells = screen.getAllByRole("cell").map((c) => c.textContent);
    expect(cells).toContain("4 °C");
    expect(cells).toContain("⚠ 9.5 °C");
  });

  it("shows a tooltip for the nearest reading on hover and hides it on leave", () => {
    render(<TempChart points={series([4, 5, 9.5])} min={2} max={8} locale="en-GB" label="Temp" />);
    const svg = screen.getByRole("img", { name: "Temp" });
    svg.getBoundingClientRect = () => ({ left: 0, top: 0, width: 720, height: 200, right: 720, bottom: 200, x: 0, y: 0, toJSON: () => ({}) });
    fireEvent.pointerMove(svg, { clientX: 715, clientY: 50 });
    expect(screen.getByText("⚠ 9.5 °C", { selector: "div" })).toBeInTheDocument();
    fireEvent.pointerLeave(svg);
    expect(screen.queryByText("⚠ 9.5 °C", { selector: "div" })).toBeNull();
  });

  it("works without a configured range", () => {
    const { container } = render(<TempChart points={series([4, 30])} min={null} max={null} locale="en-GB" label="Temp" />);
    expect(container.querySelector('rect[fill="var(--viz-band)"]')).toBeNull();
    expect(container.querySelectorAll('circle[fill="var(--status-critical)"]')).toHaveLength(0);
  });
});
