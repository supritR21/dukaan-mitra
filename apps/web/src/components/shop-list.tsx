"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { authClient } from "@/lib/auth-client";
import { businessApi, type Shop } from "@/lib/api-client";

export function ShopList({ userName }: { userName: string }) {
  const router = useRouter();
  const [shops, setShops] = useState<Shop[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [creatingDemo, setCreatingDemo] = useState(false);
  useEffect(() => {
    businessApi<Shop[]>("/shops").then(setShops).catch(cause => setError(cause.message)).finally(() => setLoading(false));
  }, []);

  async function signOut() {
    await authClient.signOut();
    router.push("/login");
    router.refresh();
  }

  async function openDemo() {
    setCreatingDemo(true);
    setError("");
    try {
      const shop = await businessApi<Shop>("/shops/demo", { method: "POST" });
      router.push(`/shops/${shop.id}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not open demo shop.");
    } finally {
      setCreatingDemo(false);
    }
  }

  return <main className="mx-auto max-w-5xl px-6 py-12">
    <div className="flex flex-wrap items-center justify-between gap-4"><div><p className="text-sm text-teal-700">Welcome, {userName}</p><h1 className="mt-2 text-3xl font-bold">Your shops</h1></div><button onClick={() => void signOut()} className="text-sm font-semibold text-slate-600">Sign out</button></div>
    <p className="mt-4 text-slate-600">Choose a shop to manage. Every shop has its own data and membership.</p>
    <div className="mt-8 flex flex-wrap gap-3"><Link href="/onboarding" className="rounded-xl bg-teal-800 px-5 py-3 font-semibold text-white">Add a shop</Link><button onClick={() => void openDemo()} disabled={creatingDemo} className="rounded-xl border border-teal-300 px-5 py-3 font-semibold text-teal-900 disabled:opacity-50">{creatingDemo ? "Preparing demo…" : "Explore synthetic demo"}</button></div>
    {loading && <p className="mt-8">Loading shops…</p>}
    {error && <p role="alert" className="mt-8 text-red-700">{error}</p>}
    {!loading && !error && shops.length === 0 && <p className="mt-8 rounded-xl bg-white p-6">No shops yet. Add your first shop to begin.</p>}
    <div className="mt-8 grid gap-4 md:grid-cols-2">{shops.map(shop => <Link key={shop.id} href={`/shops/${shop.id}`} className="rounded-2xl border border-teal-100 bg-white p-6 shadow-sm hover:border-teal-400"><div className="flex justify-between gap-3"><h2 className="text-xl font-bold">{shop.name}</h2><span className="rounded-full bg-teal-50 px-3 py-1 text-xs font-semibold text-teal-800">{shop.role}</span></div><p className="mt-2 text-slate-600">{shop.category} · {shop.location}</p>{shop.is_demo && <p className="mt-3 text-xs font-semibold text-amber-700">Synthetic demo shop</p>}</Link>)}</div>
  </main>;
}
