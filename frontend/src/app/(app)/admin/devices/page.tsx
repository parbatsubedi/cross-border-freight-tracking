"use client";

import { useState } from "react";
import useSWR from "swr";
import { Button, Card, ErrorNote, Field, Input, PageHeader, Select, Spinner, Table, Td } from "@/components/ui";
import { api, call } from "@/lib/api/client";
import { isAdmin, useAuth } from "@/lib/auth";
import { fmtRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n";

export default function Devices() {
  const { t, te, locale } = useI18n();
  const { user } = useAuth();
  const admin = isAdmin(user);
  const list = useSWR("devices", () => call(api.GET("/devices", { params: { query: { limit: 200 } } })));
  const companies = useSWR(admin ? "companies-all" : null, () => call(api.GET("/companies", { params: { query: { limit: 200 } } })));
  const [identifier, setIdentifier] = useState("");
  const [type, setType] = useState<"IOT_TRACKER" | "MOBILE_APP">("IOT_TRACKER");
  const [companyId, setCompanyId] = useState("");
  const [error, setError] = useState<unknown>(null);
  const names = new Map((companies.data?.items ?? []).map((c) => [c.company_id, c.name]));

  const act = async (fn: () => Promise<unknown>) => {
    setError(null);
    try { await fn(); await list.mutate(); } catch (e) { setError(e); }
  };

  return (
    <>
      <PageHeader title={t("devices.title")} />
      <ErrorNote error={error ?? list.error} />
      <div className="mt-4 grid gap-6 xl:grid-cols-3">
        <Card title={t("devices.title")} className="xl:col-span-2">
          {!list.data ? <Spinner /> : (
            <Table head={[t("devices.identifier"), t("devices.type"), ...(admin ? [t("users.company")] : []), t("devices.lastSeen"), t("common.status")]}>
              {list.data.items.map((d) => (
                <tr key={d.device_id}>
                  <Td className="font-mono">{d.device_identifier}</Td>
                  <Td>{te(d.device_type)}</Td>
                  {admin && <Td className="text-slate-600">{d.company_id ? names.get(d.company_id) ?? "…" : "—"}</Td>}
                  <Td className="text-slate-600">{d.last_seen_at ? fmtRelative(d.last_seen_at, locale) : t("common.never")}</Td>
                  <Td>
                    <button className={d.is_active ? "text-xs text-green-700" : "text-xs text-slate-400"}
                            onClick={() => act(() => call(api.PATCH("/devices/{device_id}", { params: { path: { device_id: d.device_id } }, body: { is_active: !d.is_active } })))}>
                      {d.is_active ? `● ${t("common.active")}` : `○ ${t("common.inactive")}`}
                    </button>
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
        <Card title={t("devices.new")}>
          <form className="space-y-3" onSubmit={(e) => {
            e.preventDefault();
            act(async () => {
              await call(api.POST("/devices", { body: { device_identifier: identifier.trim(), device_type: type, is_active: true, company_id: admin && companyId ? companyId : null } }));
              setIdentifier("");
            });
          }}>
            <Field label={t("devices.identifier")}><Input required minLength={3} pattern="[A-Za-z0-9._:\-]+" value={identifier} onChange={(e) => setIdentifier(e.target.value)} placeholder="356938035643809" /></Field>
            <Field label={t("devices.type")}>
              <Select value={type} onChange={(e) => setType(e.target.value as typeof type)}>
                <option value="IOT_TRACKER">{te("IOT_TRACKER")}</option>
                <option value="MOBILE_APP">{te("MOBILE_APP")}</option>
              </Select>
            </Field>
            {admin && (
              <Field label={t("users.company")}>
                <Select value={companyId} onChange={(e) => setCompanyId(e.target.value)}>
                  <option value="">—</option>
                  {(companies.data?.items ?? []).map((c) => <option key={c.company_id} value={c.company_id}>{c.name}</option>)}
                </Select>
              </Field>
            )}
            <Button type="submit">{t("common.create")}</Button>
          </form>
        </Card>
      </div>
    </>
  );
}
