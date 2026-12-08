"use client";

import Link from "next/link";
import type { S } from "@/lib/api/client";
import { fmtDateTime, fmtNumber } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { AlertBadge } from "./badges";
import { EmptyState } from "./ui";

/** One-line human summary of an alert's details. */
export function alertSummary(a: S["AlertEventRead"], locale: string): string {
  const d = a.details as Record<string, unknown>;
  const parts: string[] = [];
  if (typeof d.geofence_name === "string") parts.push(d.geofence_name);
  if (typeof d.stop_minutes === "number") parts.push(`${fmtNumber(d.stop_minutes / 60, locale)} h`);
  if (typeof d.route_offset_m === "number") parts.push(`${fmtNumber(d.route_offset_m, locale, 0)} m`);
  if (typeof d.temperature_c === "number") parts.push(`${fmtNumber(d.temperature_c, locale)} °C`);
  if (typeof d.humidity_pct === "number" && a.event_type === "HUMIDITY_EXCURSION") parts.push(`${fmtNumber(d.humidity_pct, locale)} %`);
  if (d.trigger === "isolation_forest") parts.push("Isolation Forest");
  return parts.join(" · ");
}

export function AlertList({ alerts, linkShipment = false }: { alerts: S["AlertEventRead"][]; linkShipment?: boolean }) {
  const { t, locale } = useI18n();
  if (alerts.length === 0) return <EmptyState>{t("common.noData")}</EmptyState>;
  return (
    <ol className="space-y-3">
      {alerts.map((a) => (
        <li key={a.event_id} className="flex gap-3">
          <div className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-slate-300" aria-hidden />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <AlertBadge type={a.event_type} />
              <time className="text-xs text-slate-500" dateTime={a.occurred_at}>{fmtDateTime(a.occurred_at, locale)}</time>
            </div>
            <p className="mt-1 truncate text-sm text-slate-600">
              {alertSummary(a, locale)}
              {linkShipment && (
                <>
                  {alertSummary(a, locale) ? " · " : ""}
                  <Link href={`/shipments/${a.shipment_id}`} className="font-medium text-brand-600 hover:underline">
                    {t("shipment.route")} →
                  </Link>
                </>
              )}
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}
