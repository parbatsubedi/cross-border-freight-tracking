"use client";

import { useState } from "react";
import useSWR from "swr";
import { Button, Card, ErrorNote, Field, Input, PageHeader, Select, Spinner, Table, Td } from "@/components/ui";
import { api, call, type S } from "@/lib/api/client";
import { isAdmin, useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";

type CompanyType = S["CompanyRead"]["company_type"];
const TYPES: CompanyType[] = ["IMPORTER", "EXPORTER", "FORWARDER", "CLEARING_AGENT"];

export default function Companies() {
  const { t, te } = useI18n();
  const { user } = useAuth();
  const list = useSWR("companies-all", () => call(api.GET("/companies", { params: { query: { limit: 200 } } })));
  const [f, setF] = useState({ name: "", pan_vat_no: "", company_type: "IMPORTER" as CompanyType });
  const [error, setError] = useState<unknown>(null);

  return (
    <>
      <PageHeader title={t("companies.title")} />
      <ErrorNote error={error ?? list.error} />
      <div className="mt-4 grid gap-6 xl:grid-cols-3">
        <Card title={t("companies.title")} className="xl:col-span-2">
          {!list.data ? <Spinner /> : (
            <Table head={[t("common.name"), t("companies.pan"), t("common.type")]}>
              {list.data.items.map((c) => (
                <tr key={c.company_id}>
                  <Td className="font-medium">{c.name}</Td>
                  <Td className="font-mono text-slate-600">{c.pan_vat_no}</Td>
                  <Td>{te(c.company_type)}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
        {isAdmin(user) && (
          <Card title={t("companies.new")}>
            <form className="space-y-3" onSubmit={async (e) => {
              e.preventDefault();
              setError(null);
              try {
                await call(api.POST("/companies", { body: f }));
                setF({ ...f, name: "", pan_vat_no: "" });
                await list.mutate();
              } catch (err) { setError(err); }
            }}>
              <Field label={t("common.name")}><Input required minLength={2} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
              <Field label={t("companies.pan")} hint="9 digits"><Input required pattern="\d{9}" value={f.pan_vat_no} onChange={(e) => setF({ ...f, pan_vat_no: e.target.value })} /></Field>
              <Field label={t("common.type")}>
                <Select value={f.company_type} onChange={(e) => setF({ ...f, company_type: e.target.value as CompanyType })}>
                  {TYPES.map((c) => <option key={c} value={c}>{te(c)}</option>)}
                </Select>
              </Field>
              <Button type="submit">{t("common.create")}</Button>
            </form>
          </Card>
        )}
      </div>
    </>
  );
}
