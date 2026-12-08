"use client";

import { SWRConfig } from "swr";
import { AuthProvider, useAuth } from "@/lib/auth";
import { I18nProvider } from "@/lib/i18n";

function WithI18n({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  return <I18nProvider userLang={user?.preferred_lang}>{children}</I18nProvider>;
}

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <SWRConfig value={{ revalidateOnFocus: true, shouldRetryOnError: false }}>
      <AuthProvider>
        <WithI18n>{children}</WithI18n>
      </AuthProvider>
    </SWRConfig>
  );
}
