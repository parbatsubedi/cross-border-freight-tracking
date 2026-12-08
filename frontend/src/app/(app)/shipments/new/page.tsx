"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import useSWR from "swr";
import { Button, Card, ErrorNote, Field, Input, PageHeader, Select } from "@/components/ui";
import { api, call, type S } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import { CORRIDORS } from "@/lib/corridors";
import { useI18n } from "@/lib/i18n";

interface LegDraft {
  vehicle_plate_no: string;
  driver_name: string;
  driver_phone: string;
  device_id: string;
}

const emptyLeg = (): LegDraft => ({ vehicle_plate_no: "", driver_name: "", driver_phone: "", device_id: "" });

export default function NewShipment() {
  const { t, te } = useI18n();
  const { user } = useAuth();
  const router = useRouter();
  const companies = useSWR("companies-all", () => call(api.GET("/companies", { params: { query: { limit: 200 } } })));
  const devices = useSWR("devices-active", () => call(api.GET("/devices", { params: { query: { is_active: true, limit: 200 } } })));

  const [corridor, setCorridor] = useState(CORRIDORS[0].key);
  const [f, setF] = useState({
    importer_id: "",
    clearing_agent_id: "",
    tracking_code: "",
    cargo_description: "",
    pragyapan_patra_no: "",
    origin_name: CORRIDORS[0].origin,
    destination_name: CORRIDORS[0].destination,
    dest_lat: String(CORRIDORS[0].destinationPoint.latitude),
    dest_lon: String(CORRIDORS[0].destinationPoint.longitude),
    cold_chain_enabled: false,
    temp_min_c: "2",
    temp_max_c: "8",
    humidity_max_pct: "75",
  });
  const [legs, setLegs] = useState<LegDraft[]>([emptyLeg(), emptyLeg()]);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setF((prev) => ({ ...prev, [k]: e.target.type === "checkbox" ? (e.target as HTMLInputElement).checked : e.target.value }));

  const importers = (companies.data?.items ?? []).filter((c) => c.company_type === "IMPORTER" || c.company_type === "EXPORTER");
  const agents = (companies.data?.items ?? []).filter((c) => c.company_type === "CLEARING_AGENT");

  // Pre-select the user's own company in the role it plays.
  useEffect(() => {
    if (!user?.company_id || !companies.data) return;
    if (user.role === "SME_OWNER") setF((p) => ({ ...p, importer_id: p.importer_id || user.company_id! }));
    if (user.role === "AGENT") setF((p) => ({ ...p, clearing_agent_id: p.clearing_agent_id || user.company_id! }));
  }, [user, companies.data]);

  const pickCorridor = (key: string) => {
    setCorridor(key);
    const c = CORRIDORS.find((x) => x.key === key);
    if (c) {
      setF((p) => ({ ...p, origin_name: c.origin, destination_name: c.destination,
        dest_lat: String(c.destinationPoint.latitude), dest_lon: String(c.destinationPoint.longitude) }));
    }
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const c = CORRIDORS.find((x) => x.key === corridor);
    const body: S["ShipmentCreate"] = {
      importer_id: f.importer_id,
      clearing_agent_id: f.clearing_agent_id || null,
      tracking_code: f.tracking_code.trim().toUpperCase(),
      cargo_description: f.cargo_description,
      pragyapan_patra_no: f.pragyapan_patra_no || null,
      origin_name: f.origin_name,
      destination_name: f.destination_name,
      destination_location: f.dest_lat && f.dest_lon ? { latitude: Number(f.dest_lat), longitude: Number(f.dest_lon) } : null,
      planned_route: c ? { type: "LineString", coordinates: c.coordinates } : null,
      cold_chain_enabled: f.cold_chain_enabled,
      temp_min_c: f.cold_chain_enabled && f.temp_min_c !== "" ? Number(f.temp_min_c) : null,
      temp_max_c: f.cold_chain_enabled && f.temp_max_c !== "" ? Number(f.temp_max_c) : null,
      humidity_max_pct: f.cold_chain_enabled && f.humidity_max_pct !== "" ? Number(f.humidity_max_pct) : null,
      legs: legs.map((l, i) => ({
        leg_sequence: i + 1,
        vehicle_plate_no: l.vehicle_plate_no || null,
        driver_name: l.driver_name || null,
        driver_phone: l.driver_phone || null,
        device_id: l.device_id || null,
      })),
    };
    try {
      const created = await call(api.POST("/shipments", { body }));
      router.push(`/shipments/${created.shipment_id}`);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader title={t("new.title")} />
      <form onSubmit={submit} className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          <Card title={t("shipment.cargo")}>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={t("shipment.trackingCode")} hint="NPL-CN-8842">
                <Input required pattern="[A-Za-z]{2,4}-[A-Za-z]{2}-[A-Za-z0-9]{3,12}" value={f.tracking_code} onChange={set("tracking_code")} />
              </Field>
              <Field label={`${t("shipment.pragyapan")} (${t("common.optional")})`}>
                <Input value={f.pragyapan_patra_no} onChange={set("pragyapan_patra_no")} />
              </Field>
              <div className="sm:col-span-2">
                <Field label={t("shipment.cargo")}>
                  <Input required minLength={3} value={f.cargo_description} onChange={set("cargo_description")} />
                </Field>
              </div>
              <Field label={t("new.importer")}>
                <Select required value={f.importer_id} onChange={set("importer_id")} disabled={user?.role === "SME_OWNER"}>
                  <option value="">—</option>
                  {importers.map((c) => <option key={c.company_id} value={c.company_id}>{c.name}</option>)}
                </Select>
              </Field>
              <Field label={t("new.agent")}>
                <Select value={f.clearing_agent_id} onChange={set("clearing_agent_id")} disabled={user?.role === "AGENT"}>
                  <option value="">{t("new.none")}</option>
                  {agents.map((c) => <option key={c.company_id} value={c.company_id}>{c.name}</option>)}
                </Select>
              </Field>
            </div>
          </Card>

          <Card title={t("shipment.route")}>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <Field label={t("shipment.legend.planned")}>
                  <Select value={corridor} onChange={(e) => pickCorridor(e.target.value)}>
                    {CORRIDORS.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
                    <option value="">{t("new.none")}</option>
                  </Select>
                </Field>
              </div>
              <Field label={t("shipment.origin")}><Input required value={f.origin_name} onChange={set("origin_name")} /></Field>
              <Field label={t("shipment.destination")}><Input required value={f.destination_name} onChange={set("destination_name")} /></Field>
              <Field label={`${t("new.destinationPoint")} — ${t("common.latitude")}`}>
                <Input type="number" step="any" min={-90} max={90} value={f.dest_lat} onChange={set("dest_lat")} />
              </Field>
              <Field label={t("common.longitude")}>
                <Input type="number" step="any" min={-180} max={180} value={f.dest_lon} onChange={set("dest_lon")} />
              </Field>
            </div>
          </Card>

          <Card title={t("shipment.legs")} actions={<Button type="button" variant="secondary" onClick={() => setLegs([...legs, emptyLeg()])}>+ {t("new.addLeg")}</Button>}>
            <div className="space-y-4">
              {legs.map((leg, i) => {
                const upd = (k: keyof LegDraft) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
                  setLegs(legs.map((l, j) => (j === i ? { ...l, [k]: e.target.value } : l)));
                return (
                  <fieldset key={i} className="rounded-lg p-3 ring-1 ring-slate-200">
                    <legend className="px-1 text-xs font-semibold text-slate-600">{t("shipment.leg")} {i + 1}</legend>
                    <div className="grid gap-3 sm:grid-cols-4">
                      <Field label={t("shipment.vehicle")}><Input value={leg.vehicle_plate_no} onChange={upd("vehicle_plate_no")} placeholder="BA 2 KHA 4521" /></Field>
                      <Field label={t("shipment.driver")}><Input value={leg.driver_name} onChange={upd("driver_name")} /></Field>
                      <Field label={t("shipment.driverPhone")}><Input type="tel" value={leg.driver_phone} onChange={upd("driver_phone")} placeholder="+97798…" /></Field>
                      <Field label={t("shipment.device")}>
                        <Select value={leg.device_id} onChange={upd("device_id")}>
                          <option value="">—</option>
                          {(devices.data?.items ?? []).map((d) => <option key={d.device_id} value={d.device_id}>{d.device_identifier} · {te(d.device_type)}</option>)}
                        </Select>
                      </Field>
                    </div>
                    {legs.length > 1 && (
                      <button type="button" className="mt-2 text-xs text-red-600 hover:underline" onClick={() => setLegs(legs.filter((_, j) => j !== i))}>
                        {t("new.removeLeg")}
                      </button>
                    )}
                  </fieldset>
                );
              })}
            </div>
          </Card>
        </div>

        <div className="space-y-6">
          <Card title={t("shipment.coldChain")}>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={f.cold_chain_enabled} onChange={set("cold_chain_enabled")} />
              {t("new.enableColdChain")}
            </label>
            {f.cold_chain_enabled && (
              <div className="mt-4 grid grid-cols-3 gap-3">
                <Field label={t("new.tempMin")}><Input type="number" step="0.1" value={f.temp_min_c} onChange={set("temp_min_c")} /></Field>
                <Field label={t("new.tempMax")}><Input type="number" step="0.1" value={f.temp_max_c} onChange={set("temp_max_c")} /></Field>
                <Field label={t("new.humidityMax")}><Input type="number" step="1" value={f.humidity_max_pct} onChange={set("humidity_max_pct")} /></Field>
              </div>
            )}
          </Card>
          <ErrorNote error={error ?? companies.error} />
          <Button type="submit" disabled={busy} className="w-full">{busy ? t("common.loading") : t("common.create")}</Button>
        </div>
      </form>
    </>
  );
}
