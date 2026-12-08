"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR from "swr";
import { AlertList } from "@/components/AlertList";
import { StatusBadge } from "@/components/badges";
import { Button, Card, EmptyState, ErrorNote, Input, LinkButton, PageHeader, Select, Spinner, Stat, Table, Td } from "@/components/ui";
import { api, call, type S, type ShipmentStatus } from "@/lib/api/client";
import { isEditor, useAuth } from "@/lib/auth";
import { fmtDuration, fmtRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { useLiveChannel } from "@/lib/ws";

const STATUSES: ShipmentStatus[] = ["CREATED", "IN_TRANSIT", "AT_CUSTOMS", "DELIVERED"];
const PAGE = 20;

export default function Dashboard() {
  const { t, te, locale } = useI18n();
  const { user } = useAuth();
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<ShipmentStatus | "">("");
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const h = setTimeout(() => { setQuery(q.trim()); setOffset(0); }, 300);
    return () => clearTimeout(h);
  }, [q]);

  const summary = useSWR(isEditor(user) ? "summary" : null, () => call(api.GET("/analytics/summary")), { refreshInterval: 60_000 });
  const shipments = useSWR(["shipments", query, status, offset], () =>
    call(api.GET("/shipments", { params: { query: { q: query || undefined, status: status || undefined, limit: PAGE, offset } } })),
  );
  const alerts = useSWR("alerts-feed", () => call(api.GET("/alerts", { params: { query: { limit: 15 } } })));
  const [live, setLive] = useState<S["AlertEventRead"][]>([]);

  const wsState = useLiveChannel<{ alerts: S["AlertEventRead"][] }>("/ws/alerts", (msg) => {
    setLive((prev) => [...msg.alerts.slice().reverse(), ...prev].slice(0, 30));
    shipments.mutate();
    summary.mutate();
  });

  const feed = [...live, ...(alerts.data?.items ?? []).filter((a) => !live.some((l) => l.event_id === a.event_id))].slice(0, 30);
  const s = summary.data;
  const alertCount = s ? Object.values(s.alerts_last_24h).reduce((a, b) => a + (b ?? 0), 0) : null;

  return (
    <>
      <PageHeader
        title={t("dashboard.title")}
        subtitle={t("app.tagline")}
        actions={isEditor(user) && <LinkButton href="/shipments/new">+ {t("nav.newShipment")}</LinkButton>}
      />

      {s && (
        <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat label={t("dashboard.active")} value={s.active_shipments}
                hint={`${te("IN_TRANSIT")} ${s.shipments_by_status.IN_TRANSIT ?? 0} · ${te("AT_CUSTOMS")} ${s.shipments_by_status.AT_CUSTOMS ?? 0}`} />
          <Stat label={t("dashboard.alerts24h")} value={alertCount} />
          <Stat label={t("dashboard.devices")} value={s.devices_reporting_last_hour} />
          <Stat label={t("dashboard.coldChain")} value={s.cold_chain_shipments} hint={`${te("DELIVERED")} ${s.shipments_by_status.DELIVERED ?? 0}`} />
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-3">
        <Card title={t("dashboard.shipments")} className="xl:col-span-2">
          <div className="mb-4 flex flex-wrap gap-2">
            <Input className="max-w-sm" type="search" placeholder={t("dashboard.searchPlaceholder")} value={q}
                   onChange={(e) => setQ(e.target.value)} aria-label={t("common.search")} />
            <Select className="w-auto" value={status} aria-label={t("common.status")}
                    onChange={(e) => { setStatus(e.target.value as ShipmentStatus | ""); setOffset(0); }}>
              <option value="">{t("common.all")}</option>
              {STATUSES.map((st) => <option key={st} value={st}>{te(st)}</option>)}
            </Select>
          </div>
          <ErrorNote error={shipments.error} />
          {!shipments.data ? (
            <Spinner label={t("common.loading")} />
          ) : shipments.data.items.length === 0 ? (
            <EmptyState>{t("common.noData")}</EmptyState>
          ) : (
            <>
              <Table head={[t("shipment.trackingCode"), t("shipment.cargo"), t("shipment.route"), t("common.status"), t("shipment.eta")]}>
                {shipments.data.items.map((sh) => {
                  const etaMin = sh.predicted_eta ? (new Date(sh.predicted_eta).getTime() - Date.now()) / 60000 : null;
                  return (
                    <tr key={sh.shipment_id} className="hover:bg-slate-50">
                      <Td>
                        <Link href={`/shipments/${sh.shipment_id}`} className="font-mono font-medium text-brand-600 hover:underline">
                          {sh.tracking_code}
                        </Link>
                        {sh.cold_chain_enabled && <span className="ml-1 text-violet-600" title={t("shipment.coldChain")}>❄</span>}
                      </Td>
                      <Td className="max-w-56 truncate text-slate-600">{sh.cargo_description}</Td>
                      <Td className="text-slate-600">
                        <span className="block truncate">{sh.origin_name}</span>
                        <span className="block truncate text-xs text-slate-400">→ {sh.destination_name}</span>
                      </Td>
                      <Td><StatusBadge status={sh.status} /></Td>
                      <Td className="whitespace-nowrap tabular-nums text-slate-600">
                        {sh.status === "DELIVERED" ? "—" : etaMin !== null ? fmtDuration(etaMin) : "—"}
                        <span className="block text-xs text-slate-400">{fmtRelative(sh.updated_at, locale)}</span>
                      </Td>
                    </tr>
                  );
                })}
              </Table>
              <div className="mt-4 flex items-center justify-between text-sm text-slate-500">
                <span>{offset + 1}–{Math.min(offset + PAGE, shipments.data.total)} {t("common.of")} {shipments.data.total}</span>
                <div className="flex gap-2">
                  <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>{t("common.previous")}</Button>
                  <Button variant="secondary" disabled={offset + PAGE >= shipments.data.total} onClick={() => setOffset(offset + PAGE)}>{t("common.next")}</Button>
                </div>
              </div>
            </>
          )}
        </Card>

        <Card
          title={t("dashboard.liveFeed")}
          actions={
            <span className="flex items-center gap-1.5 text-xs text-slate-500">
              <span className={`h-2 w-2 rounded-full ${wsState === "open" ? "bg-green-500" : "bg-amber-400"}`} aria-hidden />
              {wsState === "open" ? t("shipment.live") : t("shipment.reconnecting")}
            </span>
          }
        >
          {!alerts.data ? <Spinner /> : <AlertList alerts={feed} linkShipment />}
        </Card>
      </div>
    </>
  );
}
