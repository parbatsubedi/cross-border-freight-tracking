"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, call, TOKEN_KEY, USER_KEY, type Lang, type S } from "./api/client";

type User = S["UserRead"];

interface AuthState {
  user: User | null;
  ready: boolean;
  login: (phone: string, password: string) => Promise<User>;
  logout: () => void;
  updateProfile: (patch: S["UserUpdate"]) => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const token = window.localStorage.getItem(TOKEN_KEY);
    const cached = window.localStorage.getItem(USER_KEY);
    if (!token) {
      setReady(true);
      return;
    }
    if (cached) setUser(JSON.parse(cached));
    call(api.GET("/auth/me"))
      .then((u) => {
        setUser(u);
        window.localStorage.setItem(USER_KEY, JSON.stringify(u));
      })
      .catch(() => {
        window.localStorage.removeItem(TOKEN_KEY);
        window.localStorage.removeItem(USER_KEY);
        setUser(null);
      })
      .finally(() => setReady(true));
  }, []);

  const login = useCallback(async (phone_number: string, password: string) => {
    const res = await call(api.POST("/auth/login", { body: { phone_number, password } }));
    window.localStorage.setItem(TOKEN_KEY, res.access_token);
    window.localStorage.setItem(USER_KEY, JSON.stringify(res.user));
    setUser(res.user);
    return res.user;
  }, []);

  const logout = useCallback(() => {
    window.localStorage.removeItem(TOKEN_KEY);
    window.localStorage.removeItem(USER_KEY);
    setUser(null);
    window.location.href = "/login";
  }, []);

  const updateProfile = useCallback(async (patch: S["UserUpdate"]) => {
    const u = await call(api.PATCH("/auth/me", { body: patch }));
    window.localStorage.setItem(USER_KEY, JSON.stringify(u));
    setUser(u);
  }, []);

  const value = useMemo(() => ({ user, ready, login, logout, updateProfile }), [user, ready, login, logout, updateProfile]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}

export const isEditor = (u: User | null) => !!u && ["ADMIN", "SME_OWNER", "AGENT"].includes(u.role);
export const isAdmin = (u: User | null) => u?.role === "ADMIN";
export type { Lang };
