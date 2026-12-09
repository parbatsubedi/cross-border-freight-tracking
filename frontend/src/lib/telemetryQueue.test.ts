import { describe, expect, it } from "vitest";
import { ApiError } from "./api/client";
import { BATCH_SIZE, QUEUE_KEY, QUEUE_LIMIT, chunks, isRetryable, loadQueue, saveQueue } from "./telemetryQueue";

describe("isRetryable", () => {
  it("retries network failures and offline errors", () => {
    expect(isRetryable(new TypeError("Failed to fetch"))).toBe(true);
    expect(isRetryable(new Error("offline"))).toBe(true);
  });

  it("retries server errors, timeouts, rate limits and an expired login", () => {
    for (const status of [401, 408, 429, 500, 502, 503]) expect(isRetryable(new ApiError(status, "x"))).toBe(true);
  });

  it("drops fixes the server rejected permanently", () => {
    // 403: trip over / not your device, 404: unknown device, 422: invalid fix, 409: conflict
    for (const status of [400, 403, 404, 409, 422]) expect(isRetryable(new ApiError(status, "x"))).toBe(false);
  });
});

describe("offline queue storage", () => {
  it("round-trips through localStorage", () => {
    saveQueue([{ a: 1 }, { a: 2 }]);
    expect(loadQueue()).toEqual([{ a: 1 }, { a: 2 }]);
  });

  it("returns an empty queue for missing or corrupt data", () => {
    expect(loadQueue()).toEqual([]);
    localStorage.setItem(QUEUE_KEY, "{not json");
    expect(loadQueue()).toEqual([]);
    localStorage.setItem(QUEUE_KEY, JSON.stringify({ not: "an array" }));
    expect(loadQueue()).toEqual([]);
  });

  it("keeps only the newest fixes when the buffer is full", () => {
    const items = Array.from({ length: QUEUE_LIMIT + 10 }, (_, i) => i);
    saveQueue(items);
    const kept = loadQueue<number>();
    expect(kept).toHaveLength(QUEUE_LIMIT);
    expect(kept[0]).toBe(10);
    expect(kept.at(-1)).toBe(QUEUE_LIMIT + 9);
  });
});

describe("chunks", () => {
  it("splits oldest-first into batches within the API limit", () => {
    const parts = chunks(Array.from({ length: 1201 }, (_, i) => i));
    expect(parts.map((p) => p.length)).toEqual([BATCH_SIZE, BATCH_SIZE, 201]);
    expect(parts[0][0]).toBe(0);
    expect(parts[2].at(-1)).toBe(1200);
    expect(BATCH_SIZE).toBeLessThanOrEqual(1000);
  });

  it("handles an empty queue", () => {
    expect(chunks([])).toEqual([]);
  });
});
