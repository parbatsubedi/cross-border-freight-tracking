"use client";

import { useState } from "react";
import useSWR from "swr";
import { Button, Card, ErrorNote, Field, Input, PageHeader, Select, Spinner, Table, Td } from "@/components/ui";
import { api, call, type Lang, type Role } from "@/lib/api/client";
import { isAdmin, useAuth } from "@/lib/auth";
import { LANGS, useI18n } from "@/lib/i18n";

export default function Users() {
  const { t, te } = useI18n();
  const { user } = useAuth();
  const admin = isAdmin(user);
  const list = useSWR("users", () => call(api.GET("/users", { params: { query: { limit: 200 } } })));
  const companies = useSWR("companies-all", () => call(api.GET("/companies", { params: { query: { limit: 200 } } })));
  const names = new Map((companies.data?.items ?? []).map((c) => [c.company_id, c.name]));
  const roles: Role[] = admin ? ["ADMIN", "SME_OWNER", "AGENT", "DRIVER"] : ["SME_OWNER", "AGENT", "DRIVER"];
  const [f, setF] = useState({ full_name: "", phone_number: "", password: "", role: "DRIVER" as Role, preferred_lang: "ne" as Lang, company_id: "" });
  const [error, setError] = useState<unknown>(null);

  return (
    <>
      <PageHeader title={t("users.title")} />
      <ErrorNote error={error ?? list.error} />
      <div className="mt-4 grid gap-6 xl:grid-cols-3">
        <Card title={t("users.title")} className="xl:col-span-2">
          {!list.data ? <Spinner /> : (
            <Table head={[t("users.fullName"), t("login.phone"), t("users.role"), t("users.company"), t("common.language")]}>
              {list.data.items.map((u) => (
                <tr key={u.user_id}>
                  <Td className="font-medium">{u.full_name}</Td>
                  <Td className="font-mono text-slate-600">{u.phone_number}</Td>
                  <Td>{te(u.role)}</Td>
                  <Td className="text-slate-600">{u.company_id ? names.get(u.company_id) ?? "…" : "—"}</Td>
                  <Td>{LANGS.find((l) => l.code === u.preferred_lang)?.label}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
        <Card title={t("users.new")}>
          <form className="space-y-3" onSubmit={async (e) => {
            e.preventDefault();
            setError(null);
            try {
              const company_id = admin ? f.company_id || null : user?.company_id ?? null;
              await call(api.POST("/users", { body: { ...f, company_id } }));
              setF({ ...f, full_name: "", phone_number: "", password: "" });
              await list.mutate();
            } catch (err) { setError(err); }
          }}>
            <Field label={t("users.fullName")}><Input required minLength={2} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
            <Field label={t("login.phone")}><Input required type="tel" value={f.phone_number} onChange={(e) => setF({ ...f, phone_number: e.target.value })} placeholder="+97798…" /></Field>
            <Field label={t("login.password")}><Input required type="password" minLength={8} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
            <Field label={t("users.role")}>
              <Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value as Role })}>
                {roles.map((r) => <option key={r} value={r}>{te(r)}</option>)}
              </Select>
            </Field>
            {admin && (
              <Field label={t("users.company")}>
                <Select value={f.company_id} onChange={(e) => setF({ ...f, company_id: e.target.value })}>
                  <option value="">—</option>
                  {(companies.data?.items ?? []).map((c) => <option key={c.company_id} value={c.company_id}>{c.name}</option>)}
                </Select>
              </Field>
            )}
            <Field label={t("common.language")}>
              <Select value={f.preferred_lang} onChange={(e) => setF({ ...f, preferred_lang: e.target.value as Lang })}>
                {LANGS.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
              </Select>
            </Field>
            <Button type="submit">{t("common.create")}</Button>
          </form>
        </Card>
      </div>
    </>
  );
}
