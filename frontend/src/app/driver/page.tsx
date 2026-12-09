"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { StatusBadge } from "@/components/badges";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { Button, Card, ErrorNote, Spinner } from "@/components/ui";
import { api, call, type S } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import { fmtNumber, fmtRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { chunks, isRetryable, loadQueue as load, saveQueue } from "@/lib/telemetryQueue";

type Fix = S["TelemetryIn"];
const loadQueue = () => load<Fix>();

/** Mobile driver app: streams phone GPS to /telemetry, queues fixes offline and syncs them in a batch. */
export default function DriverPage() {
  const { user, ready, logout } = useAuth();
  const { t, locale } = useI18n();
  const router = useRouter();
  const assignments = useSWR(user?.role === "DRIVER" ? "assignments" : null, () => call(api.GET("/driver/assignments")));
  const [active, setActive] = useState<S["DriverAssignment"] | null>(null);
  const [watching, setWatching] = useState(false);
  const [sent, setSent] = useState(0);
  const [queued, setQueued] = useState(0);
  const [last, setLast] = useState<{ fix: Fix; result?: S["TelemetryResult"] } | null>(null);
  const [zone, setZone] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const watchId = useRef<number | null>(null);

  useEffect(() => {
    if (ready && !user) router.replace("/login?next=/driver");
    else if (ready && user && user.role !== "DRIVER") router.replace("/dashboard");
  }, [ready, user, router]);
  useEffect(() => setQueued(loadQueue().length), []);
  useEffect(() => { if (!active && assignments.data?.length) setActive(assignments.data[0]); }, [assignments.data, active]);

  const flush = useCallback(async () => {
    let q = loadQueue();
    if (!q.length || !navigator.onLine) return;
    for (const batch of chunks(q)) {
      try {
        await call(api.POST("/telemetry/batch", { body: { points: batch.map((f) => ({ ...f, is_offline_sync: true })) } }));
        setSent((n) => n + batch.length);
      } catch (e) {
        if (isRetryable(e)) break; // keep the rest for the next fix / online event
        setError(e); // permanently rejected (e.g. trip ended): drop this batch
      }
      q = q.slice(batch.length);
      saveQueue(q);
      setQueued(q.length);
    }
  }, []);

  useEffect(() => {
    window.addEventListener("online", flush);
    return () => window.removeEventListener("online", flush);
  }, [flush]);

  const onPosition = useCallback(async (p: GeolocationPosition) => {
    if (!active?.device_identifier) return;
    const fix: Fix = {
      device_identifier: active.device_identifier,
      latitude: p.coords.latitude,
      longitude: p.coords.longitude,
      recorded_at: new Date(p.timestamp).toISOString(),
      speed_kmh: p.coords.speed != null ? p.coords.speed * 3.6 : null,
      altitude_m: p.coords.altitude,
      accuracy_m: p.coords.accuracy,
      is_offline_sync: false,
    };
    setLast({ fix });
    try {
      if (!navigator.onLine) throw new Error("offline");
      const result = await call(api.POST("/telemetry", { body: fix }));
      setSent((n) => n + 1);
      setLast({ fix, result });
      setError(null);
      flush();
      const inside = await call(api.GET("/geofences/contains", { params: { query: { latitude: fix.latitude, longitude: fix.longitude } } })).catch(() => null);
      setZone(inside && inside.inside.length ? inside.inside.map((g) => g.name).join(", ") : null);
    } catch (e) {
      if (isRetryable(e)) {
        const q = [...loadQueue(), fix];
        saveQueue(q);
        setQueued(q.length);
      }
      if (navigator.onLine) setError(e);
    }
  }, [active, flush]);

  const start = () => {
    setError(null);
    watchId.current = navigator.geolocation.watchPosition(onPosition, (err) => {
      setError(err.code === err.PERMISSION_DENIED ? t("driver.permissionDenied") : err.message);
      stop();
    }, { enableHighAccuracy: true, maximumAge: 5000, timeout: 30000 });
    setWatching(true);
  };
  const stop = () => {
    if (watchId.current !== null) navigator.geolocation.clearWatch(watchId.current);
    watchId.current = null;
    setWatching(false);
  };
  useEffect(() => () => { if (watchId.current !== null) navigator.geolocation.clearWatch(watchId.current); }, []);

  if (!ready || !user) return <div className="p-8"><Spinner /></div>;
  const secure = typeof window === "undefined" || window.isSecureContext;

  return (
    <div className="mx-auto min-h-screen max-w-md space-y-4 px-4 py-5">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold">{t("driver.title")}</h1>
          <p className="text-sm text-slate-500">{user.full_name}</p>
        </div>
        <div className="flex items-center gap-3">
          <LanguageSwitcher compact />
          <button onClick={logout} className="text-sm text-slate-500">{t("nav.logout")}</button>
        </div>
      </header>

      {!secure && <ErrorNote error={t("driver.needHttps")} />}
      <ErrorNote error={error ?? assignments.error} />

      <Card title={t("driver.assignments")}>
        {!assignments.data ? <Spinner /> : assignments.data.length === 0 ? (
          <p className="text-sm text-slate-500">{t("driver.noAssignments")}</p>
        ) : (
          <div className="space-y-2">
            {assignments.data.map((a) => (
              <button key={a.leg.leg_id} disabled={watching} onClick={() => setActive(a)}
                      className={`w-full rounded-lg p-3 text-left ring-1 ${active?.leg.leg_id === a.leg.leg_id ? "ring-2 ring-brand-500" : "ring-slate-200"}`}>
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold">{a.shipment.tracking_code}</span>
                  <StatusBadge status={a.shipment.status} />
                </div>
                <p className="mt-1 text-sm text-slate-600">{a.shipment.origin_name} → {a.shipment.destination_name}</p>
                <p className="text-xs text-slate-400">{t("shipment.leg")} {a.leg.leg_sequence} · {a.leg.vehicle_plate_no ?? "—"} · {a.device_identifier ?? "—"}</p>
              </button>
            ))}
          </div>
        )}
      </Card>

      {active && (
        <Card>
          <div className="flex items-center gap-2 text-sm font-medium">
            <span className={`h-2.5 w-2.5 rounded-full ${watching ? "bg-green-500" : "bg-slate-300"}`} aria-hidden />
            {watching ? t("driver.tracking") : t("driver.idle")}
          </div>
          <Button className="mt-4 w-full py-4 text-base" variant={watching ? "secondary" : "primary"}
                  disabled={!secure || !active.device_identifier} onClick={watching ? stop : start}>
            {watching ? t("driver.stop") : t("driver.start")}
          </Button>
          <p className="mt-2 text-xs text-slate-500">{t("driver.keepOpen")} {t("driver.offline")}</p>
          <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
            <div><dt className="text-xs text-slate-500">{t("driver.sent")}</dt><dd className="font-semibold tabular-nums">{sent}</dd></div>
            <div><dt className="text-xs text-slate-500">{t("driver.queued")}</dt><dd className="font-semibold tabular-nums">{queued}</dd></div>
            <div><dt className="text-xs text-slate-500">{t("driver.accuracy")}</dt><dd className="tabular-nums">{last?.fix.accuracy_m != null ? `±${fmtNumber(last.fix.accuracy_m, locale, 0)} m` : "—"}</dd></div>
            <div><dt className="text-xs text-slate-500">{t("driver.lastFix")}</dt><dd>{last ? fmtRelative(last.fix.recorded_at, locale) : "—"}</dd></div>
            <div className="col-span-2"><dt className="text-xs text-slate-500">{t("driver.zone")}</dt><dd>{zone ?? t("driver.outside")}</dd></div>
            {last?.result?.shipment_status && (
              <div className="col-span-2"><dt className="text-xs text-slate-500">{t("driver.status")}</dt><dd><StatusBadge status={last.result.shipment_status} /></dd></div>
            )}
          </dl>
        </Card>
      )}
    </div>
  );
}
