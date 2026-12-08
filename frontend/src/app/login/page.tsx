"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { Button, ErrorNote, Field, Input } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";

const DEMO = [
  ["+9779800000001", "SME_OWNER"],
  ["+9779800000002", "AGENT"],
  ["+9779800000000", "ADMIN"],
  ["+9779800000003", "DRIVER"],
] as const;

function LoginForm() {
  const { login } = useAuth();
  const { t, te } = useI18n();
  const router = useRouter();
  const next = useSearchParams().get("next");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const user = await login(phone.trim(), password);
      router.replace(user.role === "DRIVER" ? "/driver" : next && next.startsWith("/") ? next : "/dashboard");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-brand-900 via-brand-700 to-brand-500 px-4">
      <div className="w-full max-w-md">
        <div className="mb-6 text-white">
          <p className="text-sm font-medium text-brand-100">{t("app.tagline")}</p>
          <h1 className="mt-1 text-3xl font-semibold">{t("app.name")}</h1>
          <p className="mt-2 text-sm text-brand-100">{t("login.subtitle")}</p>
        </div>
        <form onSubmit={submit} className="space-y-4 rounded-2xl bg-white p-6 shadow-xl">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold">{t("login.title")}</h2>
            <LanguageSwitcher compact />
          </div>
          <Field label={t("login.phone")}>
            <Input type="tel" autoComplete="username" required value={phone} placeholder="+9779800000001"
                   onChange={(e) => setPhone(e.target.value)} />
          </Field>
          <Field label={t("login.password")}>
            <Input type="password" autoComplete="current-password" required value={password}
                   onChange={(e) => setPassword(e.target.value)} />
          </Field>
          <ErrorNote error={error} />
          <Button type="submit" disabled={busy} className="w-full">
            {busy ? t("common.loading") : t("login.submit")}
          </Button>
          <div className="border-t border-slate-100 pt-4">
            <p className="mb-2 text-xs text-slate-500">{t("login.demo")}</p>
            <div className="grid grid-cols-2 gap-2">
              {DEMO.map(([p, role]) => (
                <button key={p} type="button"
                        onClick={() => { setPhone(p); setPassword("Freight@2026"); }}
                        className="rounded-lg px-2 py-1.5 text-left text-xs ring-1 ring-slate-200 hover:bg-slate-50">
                  <span className="block font-medium text-slate-700">{te(role)}</span>
                  <span className="text-slate-500">{p}</span>
                </button>
              ))}
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}
