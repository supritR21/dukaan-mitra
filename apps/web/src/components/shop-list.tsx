"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { authClient } from "@/lib/auth-client";
import { businessApi, type Shop } from "@/lib/api-client";
import { ArrowRight, Plus, Store } from "lucide-react";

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

  return <main className="mx-auto max-w-6xl px-5 py-10 md:px-8 md:py-14">
    <div className="flex flex-wrap items-center justify-between gap-4"><Link href="/" className="flex items-center gap-2 font-extrabold tracking-tight text-[#065f46]"><span className="flex size-9 items-center justify-center rounded-xl bg-[#065f46] text-white"><Store size={19} /></span>DukaanMitra</Link><button onClick={() => void signOut()} className="text-sm font-semibold text-[#64748b] hover:text-[#065f46]">Sign out</button></div>
    <div className="mt-12"><p className="dm-eyebrow">Welcome, {userName}</p><h1 className="mt-2 text-3xl font-extrabold tracking-tight md:text-4xl">Your shops</h1><p className="mt-3 text-sm leading-7 text-[#64748b]">Choose a shop to manage. Every shop has its own records and membership.</p></div>
    <div className="mt-7 flex flex-wrap gap-3"><Link href="/onboarding" className="dm-button"><Plus size={17} /> Add a shop</Link><button onClick={() => void openDemo()} disabled={creatingDemo} className="dm-button-secondary">{creatingDemo ? "Preparing demo…" : "Explore synthetic demo"}</button></div>
    {loading && <div className="mt-8 grid gap-4 md:grid-cols-2" aria-busy="true"><div className="dm-skeleton h-40" /><div className="dm-skeleton h-40" /><p className="sr-only">Loading shops…</p></div>}
    {error && <p role="alert" className="mt-8 text-red-700">{error}</p>}
    {!loading && !error && shops.length === 0 && <p className="dm-card mt-8 p-6 text-sm text-[#64748b]">No shops yet. Add your first shop to begin.</p>}
    <div className="mt-8 grid gap-4 md:grid-cols-2">{shops.map(shop => <Link key={shop.id} href={`/shops/${shop.id}`} className="dm-card group p-6 transition-colors hover:border-[#a3d9bd]"><div className="flex items-start justify-between gap-3"><span className="flex size-11 items-center justify-center rounded-xl bg-[#eaf7ef] font-bold text-[#065f46]">{shop.name.slice(0, 1).toUpperCase()}</span><span className="rounded-full bg-[#eaf7ef] px-3 py-1 text-xs font-semibold capitalize text-[#065f46]">{shop.role}</span></div><h2 className="mt-5 text-lg font-bold">{shop.name}</h2><p className="mt-2 text-sm text-[#64748b]">{shop.category} · {shop.location}</p><div className="mt-5 flex items-center justify-between text-xs font-bold text-[#065f46]">{shop.is_demo ? "Synthetic demo shop" : "Open shop"} <ArrowRight size={17} className="transition-transform group-hover:translate-x-1" /></div></Link>)}</div>
  </main>;
}
