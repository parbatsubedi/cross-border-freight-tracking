"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { StatusBadge } from "@/components/badges";
import { SimulationProgress, type Simulation } from "@/components/DemoSimulator";
import { Button, Card, ErrorNote, Field, PageHeader, Select, Spinner, Table, Td } from "@/components/ui";
import { api, call } from "@/lib/api/client";
import { fmtTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n";

export default function SimulatorPage() {
  const { t, locale } = useI18n();
  const shipments = useSWR("sim-shipments", () => call(api.GET("/shipments", { params: { query: { limit: 100 } } })));
  const runs = useSWR<Simulation[]>("simulations", () => call(api.GET("/demo/simulations")), {
    refreshInterval: (data) => (data?.some((r) => r.state === "running") ? 2000 : 10000),
  });
  const [template, setTemplate] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const byShipment = new Map((runs.data ?? []).map((r) => [r.shipment_id, r]));
  // Automated-test shipments (TST-…) are hidden; the seeded demo shipments (NPL-…) come first.
  const visible = (shipments.data?.items ?? [])
    .filter((s) => !s.tracking_code.startsWith("TST-"))
    .sort((a, b) => Number(b.tracking_code.startsWith("NPL-")) - Number(a.tracking_code.startsWith("NPL-")));
  const templates = visible.filter((s) => !s.tracking_code.startsWith("SIM-"));
  const chosen = template || templates[0]?.shipment_id || "";

  const generate = async () => {
    setBusy(true);
    setError(null);
    try {
      await call(api.POST("/demo/history-trips", {
        body: {
          template_shipment_id: chosen, customs_hold_hours: 4, landslide_hours: 2.5, route_deviation: true,
          door_tamper: true, temperature_excursion: true, gps_spikes: true, speed_kmh: 35, seed: Math.floor(Math.random() * 1000),
        },
      }));
      await Promise.all([runs.mutate(), shipments.mutate()]);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader title={t("sim.title")} subtitle={t("sim.pageIntro")} />
      <ErrorNote error={error ?? shipments.error ?? runs.error} />
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          <Card title={t("sim.runs")}>
            {!runs.data ? <Spinner /> : runs.data.length === 0 ? (
              <p className="text-sm text-slate-400">{t("common.noData")}</p>
            ) : (
              <ul className="divide-y divide-slate-100">
                {runs.data.map((r) => (
                  <li key={r.shipment_id} className="py-3">
                    <p className="mb-2 flex items-center justify-between text-sm">
                      <Link href={`/shipments/${r.shipment_id}`} className="font-mono font-medium text-brand-700 hover:underline">{r.tracking_code}</Link>
                      <span className="text-xs text-slate-500">
                        {r.mode === "live" ? t("sim.live") : t("sim.history")} · {fmtTime(r.started_at, locale)}
                      </span>
                    </p>
                    <SimulationProgress run={r} />
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title={t("sim.shipments")}>
            {!shipments.data ? <Spinner /> : (
              <Table head={[t("shipment.trackingCode"), t("common.status"), t("sim.title"), ""]}>
                {visible.map((s) => {
                  const run = byShipment.get(s.shipment_id);
                  return (
                    <tr key={s.shipment_id}>
                      <Td className="font-mono">{s.tracking_code}</Td>
                      <Td><StatusBadge status={s.status} /></Td>
                      <Td className="text-slate-600">
                        {run ? `${t(`sim.${run.state}` as const)} · ${Math.round(run.progress_pct)}%` : "—"}
                      </Td>
                      <Td>
                        <Link href={`/shipments/${s.shipment_id}`} className="text-sm font-medium text-brand-700 hover:underline">
                          {t("sim.open")} →
                        </Link>
                      </Td>
                    </tr>
                  );
                })}
              </Table>
            )}
          </Card>
        </div>

        <Card title={t("sim.historyTitle")}>
          <div className="space-y-3">
            <p className="text-xs text-slate-500">{t("sim.historyHelp")}</p>
            <Field label={t("sim.template")}>
              <Select value={chosen} onChange={(e) => setTemplate(e.target.value)}>
                {templates.map((s) => <option key={s.shipment_id} value={s.shipment_id}>{s.tracking_code}</option>)}
              </Select>
            </Field>
            <Button className="w-full" disabled={busy || !chosen} onClick={generate}>{t("sim.generate")}</Button>
          </div>
        </Card>
      </div>
    </>
  );
}
