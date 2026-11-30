"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { businessApi, type Shop } from "@/lib/api-client";
import { ShopPageHeader } from "@/components/shop-page-header";
import { useDashboardLanguage } from "@/components/dashboard-shell";

type Preferences = { enabled: boolean; low_stock: boolean; expiry: boolean; overdue_credit: boolean;
  daily_summary: boolean; weekly_summary: boolean; scheduled_enabled: boolean };
type Notice = { id: string; kind: string; title: string; message: string;
  details: Record<string, string | number | null>; created_at: string; read_at: string | null };
const labels: Record<keyof Preferences, string> = {
  enabled: "Enable notifications", low_stock: "Low stock", expiry: "Expiring batches",
  overdue_credit: "Overdue customer credit", daily_summary: "Daily business summary",
  weekly_summary: "Weekly business summary", scheduled_enabled: "Scheduled generation",
};

export function NotificationsWorkspace({ shopId }: { shopId: string }) {
  const root = `/shops/${shopId}`;
  const client = useQueryClient();
  const [draft, setDraft] = useState<Preferences | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const shop = useQuery({ queryKey: ["notification-shop", shopId], queryFn: () => businessApi<Shop>(root) });
  const preferences = useQuery({ queryKey: ["notification-preferences", shopId],
    queryFn: () => businessApi<Preferences>(`${root}/notifications/preferences`) });
  const inbox = useQuery({ queryKey: ["notification-inbox", shopId],
    queryFn: () => businessApi<Notice[]>(`${root}/notifications`) });
  const values = draft ?? preferences.data;
  const hindi = useDashboardLanguage() === "hi";

  async function save() {
    if (!values) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await businessApi<Preferences>(`${root}/notifications/preferences`, {
        method: "PUT", body: JSON.stringify(values),
      });
      client.setQueryData(["notification-preferences", shopId], result);
      setDraft(null); setNotice("Preferences saved.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); }
    finally { setBusy(false); }
  }

  async function refresh() {
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await businessApi<{ created: number }>(`${root}/notifications/refresh`, { method: "POST" });
      await client.invalidateQueries({ queryKey: ["notification-inbox", shopId] });
      setNotice(`${result.created} new notification${result.created === 1 ? "" : "s"}. Existing alerts for this period were not duplicated.`);
    } catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); }
    finally { setBusy(false); }
  }

  async function markRead(id: string) {
    try {
      await businessApi(`${root}/notifications/${id}/read`, { method: "POST" });
      await client.invalidateQueries({ queryKey: ["notification-inbox", shopId] });
    } catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); }
  }

  return <div className="min-w-0 bg-[#f8faf7] text-[#172b24]">
    <ShopPageHeader shopId={shopId} title={hindi ? "सूचनाएँ" : "Notifications"} subtitle={shop.data?.name ?? "Your shop"} icon={Bell} active="notifications" hindi={hindi} />
    <main className="mx-auto grid max-w-7xl gap-5 p-4 md:p-6 lg:grid-cols-[minmax(260px,1fr)_minmax(0,2fr)]">
      <section className="dm-card self-start p-5 md:p-6"><p className="dm-eyebrow">Your choices</p><h2 className="mt-1 text-lg font-bold">Preferences</h2><p className="mt-1 text-xs leading-6 text-[#64748b]">Choose which business alerts appear in your inbox. You can check for alerts at any time.</p>
        {preferences.isLoading && <p className="mt-4 text-sm text-slate-500">Loading…</p>}
        {values && <div className="mt-4 space-y-2">{(Object.keys(labels) as (keyof Preferences)[]).map(key => <label key={key} className="flex min-h-12 items-center justify-between gap-3 rounded-xl border border-[#e2e8e4] p-3 text-sm hover:bg-[#f8faf7]"><span>{labels[key]}</span><input type="checkbox" checked={values[key]} disabled={shop.data?.role !== "owner"} onChange={event => setDraft(current => ({ ...(current ?? values), [key]: event.target.checked }))} className="size-5 accent-[#065f46]" /></label>)}</div>}
        {shop.data?.role === "owner" && <button type="button" disabled={busy || !draft} onClick={save} className="dm-button mt-4">Save preferences</button>}
      </section>
      <section className="dm-card p-5 md:p-6"><div className="flex flex-wrap items-center justify-between gap-3"><div><p className="dm-eyebrow">Shop activity</p><h2 className="mt-1 text-lg font-bold">Inbox</h2><p className="text-xs text-[#64748b]">{inbox.data?.filter(item => !item.read_at).length ?? 0} unread · Latest 100</p></div><button type="button" onClick={refresh} disabled={busy} className="dm-button-secondary">{busy ? "Checking…" : "Check now"}</button></div>
        {error && <p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}{notice && <p role="status" className="mt-3 text-sm text-teal-800">{notice}</p>}
        {inbox.isLoading && <p className="mt-5 text-sm text-slate-500">Loading inbox…</p>}
        {inbox.isError && <p role="alert" className="mt-5 text-sm text-red-700">{String(inbox.error)}</p>}
        {inbox.data?.length === 0 && <p className="mt-5 text-sm text-slate-500">No notifications yet. Check now to scan current business records.</p>}
        <div className="mt-5 space-y-3">{inbox.data?.map(item => <article key={item.id} className={`rounded-xl border p-4 ${item.read_at ? "border-slate-200 bg-slate-50" : "border-teal-200 bg-teal-50"}`}><div className="flex flex-wrap justify-between gap-2"><div><h3 className="font-semibold">{item.title}</h3><p className="mt-1 text-sm text-slate-700">{item.message}</p><p className="mt-2 text-xs text-slate-500">{item.kind.replaceAll("_", " ")} · {new Date(item.created_at).toLocaleString("en-IN")}</p></div>{!item.read_at && <button type="button" onClick={() => markRead(item.id)} className="self-start text-xs font-semibold text-teal-800 underline">Mark read</button>}</div>{item.kind === "expiry" && typeof item.details.action === "string" && <div className="mt-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-950"><p className="font-semibold">Expiry action</p><p>{item.details.action}</p><p className="mt-1 text-xs">Estimated stock at risk: {String(item.details.at_risk_quantity)} · Cost value: ₹{String(item.details.at_risk_cost)} · Based on the last 14 days of recorded sales.</p></div>}{item.kind.endsWith("summary") && <div className="mt-3 grid gap-2 text-xs text-slate-700 sm:grid-cols-2"><span>Credit outstanding: ₹{String(item.details.customer_credit_outstanding ?? "—")}</span><span>Low-stock products: {String(item.details.low_stock_count ?? "—")}</span></div>}</article>)}</div>
      </section>
    </main>
  </div>;
}
