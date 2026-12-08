"use client";

import { useEffect, useRef, useState } from "react";
import { getToken } from "./api/client";

export function wsBase(): string {
  if (process.env.NEXT_PUBLIC_WS_URL) return process.env.NEXT_PUBLIC_WS_URL;
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${window.location.hostname}:8000/api/v1`;
}

export type LiveState = "connecting" | "open" | "closed";

/**
 * Subscribe to a backend WebSocket channel (e.g. `/ws/shipments/{id}` or `/ws/alerts`) with
 * automatic reconnect (exponential back-off, max 30 s). Ping/subscribed control frames are filtered.
 */
export function useLiveChannel<T = Record<string, unknown>>(path: string | null, onMessage: (msg: T) => void): LiveState {
  const [state, setState] = useState<LiveState>("connecting");
  const handler = useRef(onMessage);
  handler.current = onMessage;

  useEffect(() => {
    if (!path) return;
    let socket: WebSocket | null = null;
    let retry = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;

    const connect = () => {
      const token = getToken();
      if (!token) return;
      setState("connecting");
      socket = new WebSocket(`${wsBase()}${path}?token=${encodeURIComponent(token)}`);
      socket.onopen = () => {
        retry = 0;
        setState("open");
      };
      socket.onmessage = (ev) => {
        const data = JSON.parse(ev.data);
        if (data.type === "ping" || data.type === "subscribed") return;
        handler.current(data as T);
      };
      socket.onclose = (ev) => {
        setState("closed");
        if (stopped || ev.code === 4401 || ev.code === 4404) return;
        timer = setTimeout(connect, Math.min(30_000, 1000 * 2 ** retry++));
      };
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      socket?.close();
    };
  }, [path]);

  return state;
}
