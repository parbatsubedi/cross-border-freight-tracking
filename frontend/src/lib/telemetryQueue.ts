import { ApiError } from "./api/client";

/** Offline buffer for driver GPS fixes (localStorage), uploaded later via /telemetry/batch. */
export const QUEUE_KEY = "freight.driver.queue";
/** Keep at most this many fixes (the newest win); /telemetry/batch accepts up to 1000 per call. */
export const QUEUE_LIMIT = 2000;
export const BATCH_SIZE = 500;

/**
 * Should a failed upload be kept for retry?
 * Network failures, server errors and an expired login (401) are transient. Other 4xx answers are
 * permanent: the trip ended (403), the device is unknown (404) or the fix is invalid (422).
 */
export function isRetryable(err: unknown): boolean {
  if (!(err instanceof ApiError)) return true;
  return err.status === 401 || err.status === 408 || err.status === 429 || err.status >= 500;
}

export function loadQueue<T>(storage: Pick<Storage, "getItem"> = localStorage): T[] {
  try {
    const parsed = JSON.parse(storage.getItem(QUEUE_KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function saveQueue<T>(items: T[], storage: Pick<Storage, "setItem"> = localStorage): void {
  storage.setItem(QUEUE_KEY, JSON.stringify(items.slice(-QUEUE_LIMIT)));
}

/** Split into upload-sized chunks, oldest first. */
export function chunks<T>(items: T[], size = BATCH_SIZE): T[][] {
  const out: T[][] = [];
  for (let i = 0; i < items.length; i += size) out.push(items.slice(i, i + size));
  return out;
}
