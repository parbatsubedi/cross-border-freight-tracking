import { afterEach, describe, expect, it, vi } from "vitest";
import { fmtDateTime, fmtDuration, fmtNumber, fmtRelative, fmtTime } from "./format";

describe("fmtDuration", () => {
  it.each([
    [0, "0 min"],
    [45, "45 min"],
    [59.6, "1 h 0 min"],
    [125, "2 h 5 min"],
    [1440, "1 d 0 h"],
    [1500 + 59, "1 d 1 h"],
    [-30, "0 min"],
  ])("%s minutes -> %s", (m, expected) => {
    expect(fmtDuration(m)).toBe(expected);
  });

  it("renders missing values as a dash", () => {
    expect(fmtDuration(null)).toBe("—");
    expect(fmtDuration(undefined)).toBe("—");
  });
});

describe("fmtNumber", () => {
  it("rounds to the requested digits and localises", () => {
    expect(fmtNumber(12.345, "en-GB")).toBe("12.3");
    expect(fmtNumber(12.345, "en-GB", 0)).toBe("12");
    expect(fmtNumber(1234567, "en-GB", 0)).toBe("1,234,567");
    expect(fmtNumber(0, "en-GB")).toBe("0");
  });

  it("uses Devanagari digits for Nepali", () => {
    expect(fmtNumber(42, "ne-NP", 0)).toBe("४२");
  });

  it("renders missing values as a dash", () => {
    expect(fmtNumber(null, "en-GB")).toBe("—");
  });
});

describe("date formatting", () => {
  it("formats ISO timestamps and dashes for missing ones", () => {
    expect(fmtDateTime("2026-03-05T10:30:00Z", "en-GB")).toMatch(/2026/);
    expect(fmtTime("2026-03-05T10:30:00Z", "en-GB")).toMatch(/\d{2}:\d{2}/);
    expect(fmtDateTime(null, "en-GB")).toBe("—");
    expect(fmtTime(undefined, "en-GB")).toBe("—");
  });
});

describe("fmtRelative", () => {
  afterEach(() => vi.useRealTimers());

  it("picks the right unit", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-03-05T12:00:00Z"));
    expect(fmtRelative("2026-03-05T11:59:30Z", "en-GB")).toBe("30 seconds ago");
    expect(fmtRelative("2026-03-05T11:55:00Z", "en-GB")).toBe("5 minutes ago");
    expect(fmtRelative("2026-03-05T09:00:00Z", "en-GB")).toBe("3 hours ago");
    expect(fmtRelative("2026-03-03T12:00:00Z", "en-GB")).toBe("2 days ago");
    expect(fmtRelative("2026-03-05T14:00:00Z", "en-GB")).toBe("in 2 hours");
    expect(fmtRelative(null, "en-GB")).toBe("—");
  });
});
