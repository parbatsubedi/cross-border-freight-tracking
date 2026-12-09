import { describe, expect, it } from "vitest";
import { ApiError, call, describeError } from "./client";

describe("describeError", () => {
  it("returns a plain FastAPI detail string", () => {
    expect(describeError({ detail: "Shipment not found" })).toBe("Shipment not found");
  });

  it("flattens validation errors with their field path, without the 'body' prefix", () => {
    const body = {
      detail: [
        { loc: ["body", "tracking_code"], msg: "String should match pattern" },
        { loc: ["body", "legs", 0, "leg_sequence"], msg: "Input should be greater than 0" },
        { loc: [], msg: "Value error, leg_sequence values must be unique" },
      ],
    };
    expect(describeError(body)).toBe(
      "tracking_code: String should match pattern; legs.0.leg_sequence: Input should be greater than 0; " +
        "Value error, leg_sequence values must be unique",
    );
  });

  it("falls back for unknown bodies", () => {
    expect(describeError(null, "500 Internal Server Error")).toBe("500 Internal Server Error");
    expect(describeError("oops")).toBe("Request failed");
    expect(describeError({ detail: 42 })).toBe("Request failed");
  });
});

describe("call", () => {
  const response = (status: number) => new Response(null, { status, statusText: status === 200 ? "OK" : "Conflict" });

  it("returns data on success", async () => {
    await expect(call(Promise.resolve({ data: { ok: true }, response: response(200) }))).resolves.toEqual({ ok: true });
  });

  it("throws ApiError carrying the status and server message", async () => {
    const err = (await call(Promise.resolve({ error: { detail: "Tracking code already exists" }, response: response(409) })).catch(
      (e: unknown) => e,
    )) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(409);
    expect(err.message).toBe("Tracking code already exists");
  });

  it("treats a non-OK response without a body as an error", async () => {
    const err = (await call(Promise.resolve({ response: response(409) })).catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.message).toBe("409 Conflict");
  });
});
