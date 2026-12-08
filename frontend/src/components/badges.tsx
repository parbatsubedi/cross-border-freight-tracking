"use client";

import type { AlertType, ShipmentStatus } from "@/lib/api/client";
import { useI18n } from "@/lib/i18n";
import { cx } from "./ui";

const STATUS_STYLE: Record<ShipmentStatus, string> = {
  CREATED: "bg-slate-100 text-slate-700 ring-slate-300",
  IN_TRANSIT: "bg-blue-50 text-blue-800 ring-blue-200",
  AT_CUSTOMS: "bg-amber-50 text-amber-800 ring-amber-200",
  DELIVERED: "bg-green-50 text-green-800 ring-green-200",
};
const STATUS_ICON: Record<ShipmentStatus, string> = { CREATED: "○", IN_TRANSIT: "➜", AT_CUSTOMS: "⏸", DELIVERED: "✓" };

export function StatusBadge({ status }: { status: ShipmentStatus }) {
  const { te } = useI18n();
  return (
    <span className={cx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1", STATUS_STYLE[status])}>
      <span aria-hidden>{STATUS_ICON[status]}</span>
      {te(status)}
    </span>
  );
}

export type AlertTone = "milestone" | "anomaly" | "coldchain" | "info";

export function alertTone(t: AlertType): AlertTone {
  if (["LONG_STOP_ANOMALY", "ROUTE_DEVIATION", "TAMPER_ALERT"].includes(t)) return "anomaly";
  if (["TEMPERATURE_EXCURSION", "HUMIDITY_EXCURSION"].includes(t)) return "coldchain";
  if (["ENTER_PORT", "EXIT_CUSTOMS", "ARRIVED_DESTINATION"].includes(t)) return "milestone";
  return "info";
}

const TONE: Record<AlertTone, { cls: string; icon: string }> = {
  anomaly: { cls: "bg-red-50 text-red-800 ring-red-200", icon: "⚠" },
  coldchain: { cls: "bg-violet-50 text-violet-800 ring-violet-200", icon: "❄" },
  milestone: { cls: "bg-blue-50 text-blue-800 ring-blue-200", icon: "⚑" },
  info: { cls: "bg-slate-100 text-slate-700 ring-slate-300", icon: "•" },
};

export function AlertBadge({ type }: { type: AlertType }) {
  const { te } = useI18n();
  const tone = TONE[alertTone(type)];
  return (
    <span className={cx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1", tone.cls)}>
      <span aria-hidden>{tone.icon}</span>
      {te(type)}
    </span>
  );
}
