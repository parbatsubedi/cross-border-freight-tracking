"use client";

import { useParams } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { AlertList } from "@/components/AlertList";
import { SimulatorCard } from "@/components/DemoSimulator";
import { StatusBadge } from "@/components/badges";
import { ShipmentMap } from "@/components/map";
import { TempChart } from "@/components/TempChart";
import { Button, Card, ErrorNote, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { api, call, type S, type ShipmentStatus } from "@/lib/api/client";
import { isAdmin, isEditor, useAuth } from "@/lib/auth";
import { fmtDateTime, fmtDuration, fmtNumber, fmtRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { useLiveChannel } from "@/lib/ws";

function Metric({ label, value, sub }: { label: string; value: React.ReactNode; sub?: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className="text-lg font-semibold tabular-nums text-slate-900">{value}</dd>
      {sub && <dd className="text-xs text-slate-500">{sub}</dd>}
    </div>
  );
}

export default function ShipmentPage() {
  const { id } = useParams<{ id: string }>();
  const { t, te, locale } = useI18n();
  const { user } = useAuth();
  const editor = isEditor(user);
  const [showRaw, setShowRaw] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const opts = { path: { shipment_id: id } };
  const detail = useSWR(["shipment", id], () => call(api.GET("/shipments/{shipment_id}", { params: opts })));
  const tracking = useSWR(["tracking", id], () => call(api.GET("/shipments/{shipment_id}/tracking", { params: opts })));
  const track = useSWR(["track", id], () => call(api.GET("/shipments/{shipment_id}/track", { params: { ...opts, query: { limit: 3000 } } })));
  const alerts = useSWR(["alerts", id], () => call(api.GET("/shipments/{shipment_id}/alerts", { params: { ...opts, query: { limit: 100 } } })));
  const geofences = useSWR("geofences", () => call(api.GET("/geofences")));

  const ws = useLiveChannel<S["TelemetryResult"]>(`/ws/shipments/${id}`, (msg) => {
    tracking.mutate();
    track.mutate();
    if (msg.alerts?.length) {
      alerts.mutate();
      detail.mutate();
    } else if (msg.shipment_status && msg.shipment_status !== detail.data?.status) {
      detail.mutate();
    }
  });

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await Promise.all([detail.mutate(), tracking.mutate()]);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  if (detail.error) return <ErrorNote error={detail.error} />;
  const sh = detail.data;
  if (!sh) return <Spinner label={t("common.loading")} />;

  const pos = tracking.data?.current_position ?? null;
  const etaMinutes = tracking.data?.eta_minutes ?? null;
  const tempPoints = (track.data ?? []).filter((p) => p.temperature_c != null).map((p) => ({ t: p.recorded_at, v: p.temperature_c as number }));

  return (
    <>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-3">
            <span className="font-mono">{sh.tracking_code}</span>
            <StatusBadge status={sh.status} />
            {sh.cold_chain_enabled && (
              <span className="rounded-full bg-violet-50 px-2 py-0.5 text-xs font-medium text-violet-800 ring-1 ring-violet-200">
                ❄ {t("shipment.coldChain")} {fmtNumber(sh.temp_min_c, locale)}–{fmtNumber(sh.temp_max_c, locale)} °C
              </span>
            )}
          </span>
        }
        subtitle={`${sh.cargo_description} · ${sh.origin_name} → ${sh.destination_name}`}
        actions={
          <span className="flex items-center gap-1.5 text-xs text-slate-500">
            <span className={`h-2 w-2 rounded-full ${ws === "open" ? "bg-green-500" : "bg-amber-400"}`} aria-hidden />
            {ws === "open" ? t("shipment.live") : t("shipment.reconnecting")}
          </span>
        }
      />
      <ErrorNote error={error} />

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          <Card
            title={t("shipment.livePosition")}
            actions={
              <label className="flex items-center gap-2 text-xs text-slate-600">
                <input type="checkbox" checked={showRaw} onChange={(e) => setShowRaw(e.target.checked)} />
                {t("shipment.showRaw")}
              </label>
            }
          >
            <ShipmentMap
              route={sh.planned_route?.coordinates ?? null}
              geofences={geofences.data ?? []}
              track={track.data ?? []}
              showRaw={showRaw}
              current={pos}
              live={ws === "open" && sh.status !== "DELIVERED"}
              zoneLabel={te}
            />
            <ul className="mt-3 flex flex-wrap gap-4 text-xs text-slate-600">
              <li className="flex items-center gap-1.5"><span className="h-1 w-5 rounded bg-[#257de0]" />{t("shipment.legend.filtered")}</li>
              <li className="flex items-center gap-1.5"><span className="h-0 w-5 border-t-2 border-dashed border-slate-500" />{t("shipment.legend.planned")}</li>
              {showRaw && <li className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-[#f18a59]" />{t("shipment.legend.raw")}</li>}
            </ul>
          </Card>

          {sh.cold_chain_enabled && (
            <Card title={t("shipment.tempHistory")}>
              {tempPoints.length < 2 ? (
                <p className="text-sm text-slate-400">{t("common.noData")}</p>
              ) : (
                <TempChart points={tempPoints} min={sh.temp_min_c ?? null} max={sh.temp_max_c ?? null} locale={locale}
                           label={t("shipment.tempHistory")} />
              )}
            </Card>
          )}

          <Card title={t("shipment.timeline")}>
            {!alerts.data ? <Spinner /> : <AlertList alerts={alerts.data.items} />}
          </Card>
        </div>

        <div className="space-y-6">
          {isAdmin(user) && (
            <SimulatorCard shipmentId={id} hasRoute={!!sh.planned_route} coldChain={sh.cold_chain_enabled}
                           onStarted={() => Promise.all([detail.mutate(), tracking.mutate(), track.mutate(), alerts.mutate()])} />
          )}
          <Card
            title={t("shipment.eta")}
            actions={editor && sh.status !== "DELIVERED" && (
              <Button variant="secondary" disabled={busy || !pos}
                      onClick={() => run(() => call(api.POST("/shipments/{shipment_id}/eta", { params: opts })))}>
                ↻ {t("shipment.recomputeEta")}
              </Button>
            )}
          >
            <dl className="grid grid-cols-2 gap-4">
              <Metric label={t("shipment.eta")}
                      value={sh.status === "DELIVERED" ? te("DELIVERED") : etaMinutes != null ? fmtDuration(etaMinutes) : "—"}
                      sub={tracking.data?.predicted_eta ? fmtDateTime(tracking.data.predicted_eta, locale) : undefined} />
              <Metric label={t("shipment.remaining")}
                      value={tracking.data?.remaining_distance_km != null ? `${fmtNumber(tracking.data.remaining_distance_km, locale)} km` : "—"} />
              <Metric label={t("shipment.speed")} value={pos?.speed_kmh != null ? `${fmtNumber(pos.speed_kmh, locale, 0)} km/h` : "—"} />
              <Metric label={t("shipment.altitude")} value={pos?.altitude_m != null ? `${fmtNumber(pos.altitude_m, locale, 0)} m` : "—"} />
              {sh.cold_chain_enabled && (
                <>
                  <Metric label={t("shipment.temperature")} value={pos?.temperature_c != null ? `${fmtNumber(pos.temperature_c, locale)} °C` : "—"}
                          sub={`${t("shipment.coldChainRange")} ${fmtNumber(sh.temp_min_c, locale)}–${fmtNumber(sh.temp_max_c, locale)} °C`} />
                  <Metric label={t("shipment.humidity")} value={pos?.humidity_pct != null ? `${fmtNumber(pos.humidity_pct, locale)} %` : "—"} />
                </>
              )}
            </dl>
            <p className="mt-4 text-xs text-slate-500">
              {pos ? `${t("shipment.lastUpdate")}: ${fmtRelative(pos.recorded_at, locale)}` : t("shipment.noPosition")}
              {pos?.battery_level != null && ` · ${t("shipment.battery")} ${pos.battery_level}%`}
            </p>
          </Card>

          <Card title={t("shipment.legs")}>
            <ol className="space-y-4">
              {sh.legs.map((leg) => {
                const state = !leg.started_at ? "notStarted" : leg.ended_at ? "completed" : "inProgress";
                return (
                  <li key={leg.leg_id} className="rounded-lg p-3 ring-1 ring-slate-200">
                    <div className="flex items-center justify-between">
                      <p className="text-sm font-semibold">{t("shipment.leg")} {leg.leg_sequence}</p>
                      <span className="text-xs text-slate-500">{t(`shipment.${state}` as const)}</span>
                    </div>
                    <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
                      <dt className="text-slate-500">{t("shipment.vehicle")}</dt><dd>{leg.vehicle_plate_no ?? "—"}</dd>
                      <dt className="text-slate-500">{t("shipment.driver")}</dt><dd>{leg.driver_name ?? "—"}</dd>
                      <dt className="text-slate-500">{t("shipment.driverPhone")}</dt><dd>{leg.driver_phone ?? "—"}</dd>
                      <dt className="text-slate-500">{t("shipment.started")}</dt><dd>{fmtDateTime(leg.started_at, locale)}</dd>
                      <dt className="text-slate-500">{t("shipment.ended")}</dt><dd>{fmtDateTime(leg.ended_at, locale)}</dd>
                    </dl>
                    {editor && state !== "completed" && sh.status !== "DELIVERED" && (
                      <Button variant="secondary" className="mt-3 w-full" disabled={busy}
                              onClick={() => run(() => call(api.PATCH("/shipments/{shipment_id}/legs/{leg_id}", {
                                params: { path: { shipment_id: id, leg_id: leg.leg_id } },
                                body: state === "notStarted" ? { started_at: new Date().toISOString() } : { ended_at: new Date().toISOString() },
                              })))}>
                        {state === "notStarted" ? t("shipment.startLeg") : t("shipment.endLeg")}
                      </Button>
                    )}
                  </li>
                );
              })}
            </ol>
          </Card>

          {editor && <DetailsForm key={sh.status} shipment={sh} busy={busy} onSave={(body) => run(() => call(api.PATCH("/shipments/{shipment_id}", { params: opts, body })))} />}
        </div>
      </div>
    </>
  );
}

function DetailsForm({ shipment, busy, onSave }: {
  shipment: { pragyapan_patra_no: string | null; status: ShipmentStatus };
  busy: boolean;
  onSave: (b: S["ShipmentUpdate"]) => void;
}) {
  const { t, te } = useI18n();
  const [pp, setPp] = useState(shipment.pragyapan_patra_no ?? "");
  const [status, setStatus] = useState<ShipmentStatus>(shipment.status);
  return (
    <Card title={t("shipment.editDetails")}>
      <form className="space-y-3" onSubmit={(e) => {
        e.preventDefault();
        const body: S["ShipmentUpdate"] = { pragyapan_patra_no: pp || null };
        if (status !== shipment.status) body.status = status;
        onSave(body);
      }}>
        <Field label={t("shipment.pragyapan")}>
          <Input value={pp} onChange={(e) => setPp(e.target.value)} placeholder="PP-2083-RSG-004521" />
        </Field>
        <Field label={t("shipment.overrideStatus")}>
          <Select value={status} onChange={(e) => setStatus(e.target.value as ShipmentStatus)}>
            {(["CREATED", "IN_TRANSIT", "AT_CUSTOMS", "DELIVERED"] as const).map((s) => <option key={s} value={s}>{te(s)}</option>)}
          </Select>
        </Field>
        <Button type="submit" disabled={busy}>{t("common.save")}</Button>
      </form>
    </Card>
  );
}
