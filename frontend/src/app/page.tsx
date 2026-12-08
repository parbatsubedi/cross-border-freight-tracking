"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Spinner } from "@/components/ui";
import { useAuth } from "@/lib/auth";

export default function Home() {
  const { user, ready } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (!ready) return;
    router.replace(!user ? "/login" : user.role === "DRIVER" ? "/driver" : "/dashboard");
  }, [ready, user, router]);
  return <div className="p-8"><Spinner /></div>;
}
