"use client";

import type { Lang } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import { LANGS, useI18n } from "@/lib/i18n";
import { cx } from "./ui";

export function LanguageSwitcher({ compact = false }: { compact?: boolean }) {
  const { lang, setLang, t } = useI18n();
  const { user, updateProfile } = useAuth();

  const choose = async (l: Lang) => {
    setLang(l);
    if (user && user.preferred_lang !== l) await updateProfile({ preferred_lang: l }).catch(() => undefined);
  };

  return (
    <div role="group" aria-label={t("common.language")} className="inline-flex rounded-lg bg-slate-100 p-0.5">
      {LANGS.map((l) => (
        <button
          key={l.code}
          type="button"
          onClick={() => choose(l.code)}
          aria-pressed={lang === l.code}
          className={cx(
            "rounded-md px-2 py-1 text-xs font-medium",
            lang === l.code ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800",
          )}
        >
          {compact ? l.code.toUpperCase() : l.label}
        </button>
      ))}
    </div>
  );
}
