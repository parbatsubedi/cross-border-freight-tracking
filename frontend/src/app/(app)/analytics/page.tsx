"use client";

import { useState } from "react";
import useSWR from "swr";
import { HotspotMap } from "@/components/map";
import { Card, EmptyState, ErrorNote, Field, Input, PageHeader, Spinner, Table, Td } from "@/components/ui";
import { api, call } from "@/lib/api/client";
import { fmtDateTime, fmtDuration, fmtNumber } from "@/lib/format";
import { useI18n } from "@/lib/i18n";

export default function Analytics() {
  const { t, locale } = useI18n();
  const [eps, setEps] = useState(150);
  const [minSamples, setMinSamples] = useState(5);

  const hotspots = useSWR(["hotspots", eps, minSamples], () =>
    call(api.GET("/analytics/stop-hotspots", { params: { query: { eps_m: eps, min_samples: minSamples } } })),
  );
  const dwell = useSWR("customs-dwell", () => call(api.GET("/analytics/customs-dwell")));
  const geofences = useSWR("geofences", () => call(api.GET("/geofences")));
  const maxMean = Math.max(1, ...(dwell.data ?? []).map((d) => d.p90_hours ?? d.mean_hours ?? 0));

  return (
    <>
      <PageHeader title={t("analytics.title")} subtitle={t("app.tagline")} />
      <div className="space-y-6">
        <Card
          title={t("analytics.hotspots")}
          actions={
            <div className="flex gap-2">
              <Field label={t("analytics.eps")}>
                <Input type="number" className="w-24" min={20} max={2000} step={10} value={eps}
                       onChange={(e) => setEps(Number(e.target.value) || 150)} />
              </Field>
              <Field label={t("analytics.minSamples")}>
                <Input type="number" className="w-20" min={2} max={500} value={minSamples}
                       onChange={(e) => setMinSamples(Number(e.target.value) || 5)} />
              </Field>
            </div>
          }
        >
          <p className="mb-3 text-sm text-slate-500">{t("analytics.hotspotsHelp")}</p>
          <ErrorNote error={hotspots.error} />
          {!hotspots.data ? (
            <Spinner label={t("common.loading")} />
          ) : (
            <div className="grid gap-4 xl:grid-cols-5">
              <div className="xl:col-span-3">
                <HotspotMap
                  hotspots={hotspots.data.hotspots}
                  geofences={geofences.data ?? []}
                  describe={(h) => (
                    <span>
                      <strong>{h.sanctioned ? `✓ ${h.geofence_name}` : `⚠ ${t("analytics.unscheduled")}`}</strong><br />
                      {t("analytics.dwell")}: {fmtDuration(h.total_dwell_minutes)} · {t("analytics.shipments")}: {h.n_shipments}
                    </span>
                  )}
                />
                <ul className="mt-3 flex gap-4 text-xs text-slate-600">
                  <li className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-[#257de0]/40 ring-2 ring-[#257de0]" />✓ {t("analytics.sanctioned")}</li>
                  <li className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-[#dc3c3d]/40 ring-2 ring-[#dc3c3d]" />⚠ {t("analytics.unscheduled")}</li>
                </ul>
              </div>
              <div className="xl:col-span-2">
                {hotspots.data.hotspots.length === 0 ? (
                  <EmptyState>{t("common.noData")}</EmptyState>
                ) : (
                  <Table head={["", t("analytics.dwell"), t("analytics.points"), t("analytics.shipments")]}>
                    {hotspots.data.hotspots.map((h, i) => (
                      <tr key={i}>
                        <Td>
                          <span className={h.sanctioned ? "text-slate-700" : "font-medium text-red-700"}>
                            {h.sanctioned ? `✓ ${h.geofence_name}` : `⚠ ${t("analytics.unscheduled")}`}
                          </span>
                          <span className="block text-xs text-slate-400">
                            {h.latitude.toFixed(4)}, {h.longitude.toFixed(4)} · {fmtDateTime(h.last_seen, locale)}
                          </span>
                        </Td>
                        <Td className="tabular-nums">{fmtDuration(h.total_dwell_minutes)}</Td>
                        <Td className="tabular-nums">{h.n_points}</Td>
                        <Td className="tabular-nums">{h.n_shipments}</Td>
                      </tr>
                    ))}
                  </Table>
                )}
                <p className="mt-2 text-xs text-slate-400">{hotspots.data.points_analysed} {t("analytics.points")}</p>
              </div>
            </div>
          )}
        </Card>

        <Card title={t("analytics.customsDwell")}>
          <ErrorNote error={dwell.error} />
          {!dwell.data ? (
            <Spinner />
          ) : dwell.data.length === 0 ? (
            <EmptyState>{t("common.noData")}</EmptyState>
          ) : (
            <Table head={[t("common.name"), t("analytics.visits"), t("analytics.inProgress"), t("analytics.mean"), t("analytics.median"), t("analytics.p90"), t("analytics.max"), ""]}>
              {dwell.data.map((d) => (
                <tr key={d.geofence_id}>
                  <Td className="font-medium">{d.geofence_name}</Td>
                  <Td className="tabular-nums">{d.completed_visits}</Td>
                  <Td className="tabular-nums">{d.in_progress}</Td>
                  <Td className="tabular-nums">{fmtNumber(d.mean_hours, locale)} {t("analytics.hours")}</Td>
                  <Td className="tabular-nums">{fmtNumber(d.median_hours, locale)} {t("analytics.hours")}</Td>
                  <Td className="tabular-nums">{fmtNumber(d.p90_hours, locale)} {t("analytics.hours")}</Td>
                  <Td className="tabular-nums">{fmtNumber(d.max_hours, locale)} {t("analytics.hours")}</Td>
                  <Td className="w-48">
                    {d.mean_hours != null && (
                      <div className="relative h-3 rounded-full bg-slate-100" title={`${t("analytics.mean")} ${fmtNumber(d.mean_hours, locale)} h · P90 ${fmtNumber(d.p90_hours, locale)} h`}>
                        <div className="absolute inset-y-0 left-0 rounded-full bg-[#257de0]" style={{ width: `${(d.mean_hours / maxMean) * 100}%` }} />
                        {d.p90_hours != null && (
                          <div className="absolute -top-0.5 h-4 w-0.5 bg-slate-700" style={{ left: `${(d.p90_hours / maxMean) * 100}%` }} aria-hidden />
                        )}
                      </div>
                    )}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
    </>
  );
}
