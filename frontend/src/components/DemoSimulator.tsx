"use client";

import { useState } from "react";
import useSWR from "swr";
import { api, call, type S } from "@/lib/api/client";
import { fmtNumber, fmtTime } from "@/lib/format";
import { useI18n, type MessageKey } from "@/lib/i18n";
import { Button, Card, ErrorNote, Field, Select } from "./ui";

export type Simulation = S["SimulationStatus"];

export const DURATIONS = [2, 5, 10, 20] as const;

/** Latest simulation of a shipment, or null when none ran since the backend started. Polls while running. */
export function useSimulation(shipmentId: string, enabled = true) {
  return useSWR<Simulation | null>(
    enabled ? ["simulation", shipmentId] : null,
    async () => (await call(api.GET("/demo/simulations"))).find((r) => r.shipment_id === shipmentId) ?? null,
    { refreshInterval: (data) => (data?.state === "running" ? 2000 : 0) },
  );
}

const STATE_KEY: Record<Simulation["state"], MessageKey> = {
  running: "sim.running", finished: "sim.finished", stopped: "sim.stopped", failed: "sim.failed",
};

export function SimulationProgress({ run }: { run: Simulation }) {
  const { t, te, locale } = useI18n();
  const alerts = Object.entries(run.alerts);
  return (
    <div className="space-y-3 text-sm" data-testid="simulation-progress">
      <div className="flex items-center justify-between">
        <span className={`font-medium ${run.state === "failed" ? "text-red-700" : run.state === "running" ? "text-brand-700" : "text-slate-700"}`}>
          {run.state === "running" && <span className="mr-1.5 inline-block h-2 w-2 animate-pulse rounded-full bg-green-500" aria-hidden />}
          {t(STATE_KEY[run.state])}
          {run.shipment_status && ` · ${te(run.shipment_status)}`}
        </span>
        <span className="tabular-nums text-slate-500">{fmtNumber(run.progress_pct, locale, 0)}%</span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-valuenow={run.progress_pct} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full rounded-full bg-brand-600 transition-all" style={{ width: `${run.progress_pct}%` }} />
      </div>
      <p className="text-xs text-slate-500">
        {run.fixes_sent}/{run.fixes_total} {t("sim.progress")}
        {run.mode === "live" && ` · ${fmtNumber(run.simulated_hours, locale)} ${t("sim.compressed")} ${fmtNumber(run.speedup, locale, 0)}×`}
        {run.mode === "live" && run.state === "running" && run.ends_at && ` · ${t("sim.endsAt")} ${fmtTime(run.ends_at, locale)}`}
        {run.remaining_distance_km != null && ` · ${fmtNumber(run.remaining_distance_km, locale)} km`}
      </p>
      {run.error && <p className="text-xs text-red-700">{run.error}</p>}
      {alerts.length > 0 && (
        <div>
          <p className="mb-1 text-xs text-slate-500">{t("sim.alertsRaised")}</p>
          <ul className="flex flex-wrap gap-1.5">
            {alerts.map(([type, n]) => (
              <li key={type} className="rounded-full bg-amber-50 px-2 py-0.5 text-xs text-amber-800 ring-1 ring-amber-200">
                {te(type)}{n > 1 ? ` ×${n}` : ""}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/** Admin card on the shipment page: start/stop a virtual truck on this shipment's planned route. */
export function SimulatorCard({ shipmentId, hasRoute, coldChain, onStarted }: {
  shipmentId: string;
  hasRoute: boolean;
  coldChain: boolean;
  onStarted?: () => void;
}) {
  const { t } = useI18n();
  const sim = useSimulation(shipmentId);
  const [duration, setDuration] = useState<number>(5);
  const [opts, setOpts] = useState({ customs: true, landslide: true, deviation: true, tamper: true, excursion: true, spikes: true });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const run = sim.data ?? null;
  const running = run?.state === "running";

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await sim.mutate();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const start = () => {
    if (!window.confirm(t("sim.confirm"))) return;
    act(async () => {
      await call(api.POST("/demo/simulations", {
        body: {
          shipment_id: shipmentId, duration_minutes: duration, interval_seconds: 2,
          customs_hold_hours: opts.customs ? 3 : 0, landslide_hours: opts.landslide ? 3 : 0,
          route_deviation: opts.deviation, door_tamper: opts.tamper, temperature_excursion: opts.excursion,
          gps_spikes: opts.spikes, speed_kmh: 35, seed: Math.floor(Math.random() * 1000),
        },
      }));
      onStarted?.();
    });
  };

  const box = (key: keyof typeof opts, label: MessageKey) => (
    <label key={key} className="flex items-center gap-2 text-sm text-slate-700">
      <input type="checkbox" checked={opts[key]} disabled={running} onChange={(e) => setOpts({ ...opts, [key]: e.target.checked })} />
      {t(label)}
    </label>
  );

  return (
    <Card title={`🚚 ${t("sim.title")}`}>
      <div className="space-y-4">
        <p className="text-xs text-slate-500">{t("sim.intro")}</p>
        <ErrorNote error={error ?? sim.error} />
        {!hasRoute ? (
          <p className="text-sm text-slate-500">{t("sim.noRoute")}</p>
        ) : (
          <>
            {run && <SimulationProgress run={run} />}
            {running ? (
              <Button variant="danger" className="w-full" disabled={busy}
                      onClick={() => act(() => call(api.DELETE("/demo/simulations/{shipment_id}", { params: { path: { shipment_id: shipmentId } } })))}>
                ■ {t("sim.stop")}
              </Button>
            ) : (
              <>
                <Field label={t("sim.duration")}>
                  <Select value={duration} onChange={(e) => setDuration(Number(e.target.value))}>
                    {DURATIONS.map((d) => <option key={d} value={d}>{d} {t("sim.minutes")}</option>)}
                  </Select>
                </Field>
                <fieldset className="space-y-1.5">
                  <legend className="mb-1 text-xs font-medium text-slate-600">{t("sim.scenario")}</legend>
                  {box("customs", "sim.customs")}
                  {box("landslide", "sim.landslide")}
                  {box("deviation", "sim.deviation")}
                  {box("tamper", "sim.tamper")}
                  {coldChain && box("excursion", "sim.excursion")}
                  {box("spikes", "sim.spikes")}
                </fieldset>
                <Button className="w-full" disabled={busy} onClick={start}>▶ {t("sim.start")}</Button>
              </>
            )}
            <p className="text-xs text-slate-400">{t("sim.clockNote")}</p>
          </>
        )}
      </div>
    </Card>
  );
}
