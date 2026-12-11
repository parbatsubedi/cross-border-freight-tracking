"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { isAdmin, isEditor, useAuth } from "@/lib/auth";
import { useI18n, type MessageKey } from "@/lib/i18n";
import { LanguageSwitcher } from "./LanguageSwitcher";
import { Spinner, cx } from "./ui";

interface NavItem {
  href: string;
  key: MessageKey;
  show: (u: ReturnType<typeof useAuth>["user"]) => boolean;
}

const NAV: NavItem[] = [
  { href: "/dashboard", key: "nav.dashboard", show: () => true },
  { href: "/shipments/new", key: "nav.newShipment", show: isEditor },
  { href: "/analytics", key: "nav.analytics", show: isEditor },
];
const ADMIN_NAV: NavItem[] = [
  { href: "/admin/geofences", key: "nav.geofences", show: () => true },
  { href: "/admin/devices", key: "nav.devices", show: isEditor },
  { href: "/admin/companies", key: "nav.companies", show: () => true },
  { href: "/admin/users", key: "nav.users", show: (u) => isAdmin(u) || u?.role === "SME_OWNER" },
  { href: "/admin/simulator", key: "nav.simulator", show: isAdmin },
];

/** Authenticated layout for dashboard users; drivers are sent to the driver app. */
export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, ready, logout } = useAuth();
  const { t, te } = useI18n();
  const router = useRouter();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!ready) return;
    if (!user) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    else if (user.role === "DRIVER") router.replace("/driver");
  }, [ready, user, router, pathname]);

  useEffect(() => setOpen(false), [pathname]);

  if (!ready || !user || user.role === "DRIVER") return <div className="p-8"><Spinner label={t("common.loading")} /></div>;

  const link = (item: NavItem) =>
    item.show(user) && (
      <Link
        key={item.href}
        href={item.href}
        className={cx(
          "block rounded-lg px-3 py-2 text-sm font-medium",
          pathname.startsWith(item.href) ? "bg-brand-50 text-brand-700" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
        )}
      >
        {t(item.key)}
      </Link>
    );

  const nav = (
    <nav className="flex flex-col gap-1">
      {NAV.map(link)}
      <p className="mt-4 px-3 text-xs font-semibold uppercase tracking-wide text-slate-400">{t("nav.admin")}</p>
      {ADMIN_NAV.map(link)}
    </nav>
  );

  return (
    <div className="min-h-screen lg:flex">
      <aside className="hidden w-60 shrink-0 flex-col border-r border-slate-200 bg-white px-3 py-5 lg:flex">
        <Link href="/dashboard" className="mb-6 px-3">
          <p className="text-base font-semibold text-slate-900">{t("app.short")}</p>
          <p className="text-xs text-slate-500">{t("app.tagline")}</p>
        </Link>
        {nav}
        <div className="mt-auto space-y-3 px-3 pt-6">
          <LanguageSwitcher compact />
          <div className="text-xs text-slate-500">
            <p className="font-medium text-slate-800">{user.full_name}</p>
            <p>{te(user.role)}</p>
          </div>
          <button onClick={logout} className="text-xs font-medium text-slate-500 hover:text-slate-900">
            {t("nav.logout")}
          </button>
        </div>
      </aside>

      <div className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 lg:hidden">
        <Link href="/dashboard" className="font-semibold">{t("app.short")}</Link>
        <button onClick={() => setOpen(!open)} aria-expanded={open} className="rounded-lg px-2 py-1 text-sm ring-1 ring-slate-300">
          ☰
        </button>
      </div>
      {open && (
        <div className="space-y-4 border-b border-slate-200 bg-white px-3 py-4 lg:hidden">
          {nav}
          <div className="flex items-center justify-between px-3">
            <LanguageSwitcher compact />
            <button onClick={logout} className="text-sm text-slate-600">{t("nav.logout")}</button>
          </div>
        </div>
      )}

      <main className="min-w-0 flex-1 px-4 py-6 lg:px-8">{children}</main>
    </div>
  );
}
