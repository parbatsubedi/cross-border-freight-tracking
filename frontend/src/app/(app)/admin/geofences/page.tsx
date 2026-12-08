"use client";

import { useState } from "react";
import useSWR from "swr";
import { GeofenceEditorMap } from "@/components/map";
import { Button, Card, ErrorNote, Field, Input, PageHeader, Select, Spinner, Table, Td } from "@/components/ui";
import { api, call, type ZoneType } from "@/lib/api/client";
import { isAdmin, useAuth } from "@/lib/auth";
import { circleRing } from "@/lib/geo";
import { useI18n } from "@/lib/i18n";

const ZONES: ZoneType[] = ["ORIGIN", "BORDER_PORT", "CUSTOMS_YARD", "DESTINATION", "REST_AREA"];

export default function Geofences() {
  const { t, te } = useI18n();
  const { user } = useAuth();
  const admin = isAdmin(user);
  const list = useSWR("geofences-all", () => call(api.GET("/geofences", { params: { query: { active_only: false } } })));
  const [draft, setDraft] = useState<{ lat: number; lon: number } | null>(null);
  const [name, setName] = useState("");
  const [zone, setZone] = useState<ZoneType>("CUSTOMS_YARD");
  const [radius, setRadius] = useState(400);
  const [error, setError] = useState<unknown>(null);

  const act = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      await list.mutate();
    } catch (e) {
      setError(e);
    }
  };

  const create = (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft) return;
    act(async () => {
      await call(api.POST("/geofences", { body: { name, zone_type: zone, is_active: true, boundary: { type: "Polygon", coordinates: [circleRing(draft.lat, draft.lon, radius)] } } }));
      setName("");
      setDraft(null);
    });
  };

  return (
    <>
      <PageHeader title={t("geofences.title")} />
      <ErrorNote error={error ?? list.error} />
      <div className="mt-4 grid gap-6 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <Card>
            <GeofenceEditorMap geofences={list.data ?? []} draft={draft ? { ...draft, radius } : null}
                               onPick={(lat, lon) => admin && setDraft({ lat, lon })} zoneLabel={te} />
          </Card>
        </div>
        <div className="space-y-6">
          {admin && (
            <Card title={t("geofences.new")}>
              <form className="space-y-3" onSubmit={create}>
                <p className="text-xs text-slate-500">
                  {draft ? `${draft.lat.toFixed(5)}, ${draft.lon.toFixed(5)}` : t("geofences.clickMap")}
                </p>
                <Field label={t("common.name")}><Input required minLength={2} value={name} onChange={(e) => setName(e.target.value)} /></Field>
                <Field label={t("geofences.zoneType")}>
                  <Select value={zone} onChange={(e) => setZone(e.target.value as ZoneType)}>
                    {ZONES.map((z) => <option key={z} value={z}>{te(z)}</option>)}
                  </Select>
                </Field>
                <Field label={t("geofences.radius")}>
                  <Input type="number" min={50} max={20000} step={50} value={radius} onChange={(e) => setRadius(Number(e.target.value) || 400)} />
                </Field>
                <Button type="submit" disabled={!draft}>{t("common.create")}</Button>
              </form>
            </Card>
          )}
          <Card title={t("geofences.title")}>
            {!list.data ? <Spinner /> : (
              <Table head={[t("common.name"), t("common.type"), ""]}>
                {list.data.map((g) => (
                  <tr key={g.geofence_id}>
                    <Td>
                      <span className="font-medium">{g.name}</span>
                      {!g.is_active && <span className="ml-1 text-xs text-slate-400">({t("common.inactive")})</span>}
                    </Td>
                    <Td className="text-slate-600">{te(g.zone_type)}</Td>
                    <Td className="whitespace-nowrap text-right">
                      {admin && (
                        <>
                          <button className="text-xs text-brand-600 hover:underline"
                                  onClick={() => act(() => call(api.PATCH("/geofences/{geofence_id}", { params: { path: { geofence_id: g.geofence_id } }, body: { is_active: !g.is_active } })))}>
                            {g.is_active ? t("common.inactive") : t("common.active")}
                          </button>
                          <button className="ml-3 text-xs text-red-600 hover:underline"
                                  onClick={() => confirm(t("common.confirmDelete")) && act(() => call(api.DELETE("/geofences/{geofence_id}", { params: { path: { geofence_id: g.geofence_id } } })))}>
                            {t("common.delete")}
                          </button>
                        </>
                      )}
                    </Td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
