"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { TrendingUp } from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { businessApi, type Shop } from "@/lib/api-client";
import { ShopPageHeader } from "@/components/shop-page-header";
import { useDashboardLanguage } from "@/components/dashboard-shell";

type Forecast = {
  id: string; product_id: string; product_name: string; unit: string; generated_at: string;
  horizon_days: number; expected_demand: string | null; lower_demand: string | null;
  upper_demand: string | null; current_inventory: string; expected_stockout_date: string | null;
  suggested_replenishment: string | null; methodology: string; data_sufficiency: string;
  history_days: number; observed_days: number; mae: string | null; wape: string | null;
  daily_curve: { date: string; expected: number }[]; notes: string[];
};
type Result = { run_id: string | null; forecasts: Forecast[] };
const number = (value: string | number | null) => value === null ? "—" : new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 }).format(Number(value));

export function ForecastWorkspace({ shopId }: { shopId: string }) {
  const root = `/shops/${shopId}`;
  const queryClient = useQueryClient();
  const language = useDashboardLanguage();
  const [horizon, setHorizon] = useState(7);
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const shop = useQuery({ queryKey: ["forecast-shop", shopId], queryFn: () => businessApi<Shop>(root) });
  const latest = useQuery({ queryKey: ["forecasts", shopId], queryFn: () => businessApi<Result>(`${root}/forecasts/latest`) });
  const rows = latest.data?.forecasts ?? [];
  const active = rows.find(row => row.id === selected) ?? rows[0];
  const hindi = language === "hi";

  async function generate() {
    setBusy(true); setError("");
    try {
      const result = await businessApi<Result>(`${root}/forecasts/generate`, {
        method: "POST", body: JSON.stringify({ horizon_days: horizon }),
      });
      queryClient.setQueryData(["forecasts", shopId], result);
      setSelected(result.forecasts[0]?.id ?? null);
    } catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); }
    finally { setBusy(false); }
  }

  return <div className="min-w-0 bg-[#f8faf7] text-[#172b24]">
    <ShopPageHeader shopId={shopId} title={hindi ? "मांग का पूर्वानुमान" : "Demand forecasts"} subtitle={shop.data?.name ?? "Your shop"} icon={TrendingUp} active="forecasts" hindi={hindi} />
    <main className="mx-auto max-w-7xl space-y-5 p-4 md:p-6">
      <section className="dm-card p-5 md:p-6"><div className="flex flex-wrap items-end justify-between gap-4">
        <div><p className="dm-eyebrow">Business intelligence</p><h2 className="mt-1 text-xl font-extrabold">{hindi ? "नया पूर्वानुमान बनाएँ" : "See what demand may look like"}</h2><p className="mt-1 text-sm text-[#64748b]">{hindi ? "अगले दिनों की अपेक्षित बिक्री और स्टॉक की ज़रूरत देखें।" : "Estimate future unit sales and replenishment needs from recorded history."}</p></div>
        <div className="flex items-end gap-2"><label className="text-sm font-medium">{hindi ? "अवधि" : "Horizon"}<select value={horizon} onChange={event => setHorizon(Number(event.target.value))} className="dm-input mt-1 block"><option value={7}>7 days</option><option value={14}>14 days</option><option value={30}>30 days</option></select></label><button onClick={generate} disabled={busy} className="dm-button">{busy ? "Working…" : hindi ? "बनाएँ" : "Generate forecast"}</button></div>
      </div>{error && <p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}</section>
      {latest.isLoading && <div className="grid gap-4 lg:grid-cols-2" aria-busy="true"><div className="dm-skeleton h-72" /><div className="dm-skeleton h-72" /><p className="sr-only">Loading forecasts…</p></div>}
      {latest.isError && <p role="alert" className="text-sm text-red-700">{String(latest.error)}</p>}
      {!latest.isLoading && rows.length === 0 && <p className="dm-card p-6 text-sm text-[#64748b]">No forecast has been generated for this shop yet. Choose a planning period and generate one above.</p>}
      {rows.length > 0 && <><p className="text-xs text-slate-500">Generated {new Date(rows[0].generated_at).toLocaleString("en-IN")} · {rows[0].horizon_days} days. Ranges are indicative, not guaranteed.</p>
        <div className="grid gap-5 lg:grid-cols-[minmax(280px,1fr)_minmax(0,2fr)]">
          <section className="dm-card p-4"><h2 className="mb-3 font-bold">Products</h2><div className="business-scroll max-h-[65vh] space-y-2 overflow-auto">{rows.map(row => <button key={row.id} onClick={() => setSelected(row.id)} className={`w-full rounded-xl border p-3 text-left ${active?.id === row.id ? "border-[#10b981] bg-[#eaf7ef]" : "border-[#e2e8e4] hover:bg-[#f8faf7]"}`}><span className="flex justify-between gap-2 text-sm font-semibold"><span>{row.product_name}</span><span className="tabular-nums">{number(row.expected_demand)} {row.unit}</span></span><span className="mt-1 block text-xs text-[#64748b]">{row.data_sufficiency === "insufficient" ? "Insufficient history" : `${row.data_sufficiency} · ${row.methodology.replaceAll("_", " ")}`}</span></button>)}</div></section>
          {active && <section className="dm-card space-y-4 p-5 md:p-6"><div><p className="dm-eyebrow">Product forecast</p><h2 className="mt-1 text-xl font-extrabold">{active.product_name}</h2><p className="text-sm text-[#64748b]">{active.history_days} history days · {active.observed_days} selling days · {active.methodology.replaceAll("_", " ")}</p></div>
            {active.expected_demand === null ? <p className="rounded-xl bg-amber-50 p-4 text-sm text-amber-900">Insufficient sales history to estimate demand. Record sales or import historical sales first.</p> : <>
              <div className="grid gap-3 sm:grid-cols-3"><div className="rounded-xl bg-teal-50 p-3"><p className="text-xs text-slate-600">Expected demand</p><p className="text-2xl font-bold">{number(active.expected_demand)} <span className="text-sm">{active.unit}</span></p></div><div className="rounded-xl bg-slate-50 p-3"><p className="text-xs text-slate-600">Indicative range</p><p className="text-xl font-bold">{number(active.lower_demand)}–{number(active.upper_demand)}</p></div><div className="rounded-xl bg-amber-50 p-3"><p className="text-xs text-slate-600">Suggested replenishment</p><p className="text-2xl font-bold">{number(active.suggested_replenishment)} <span className="text-sm">{active.unit}</span></p></div></div>
              <div className="h-60 w-full" role="img" aria-label={`Daily demand forecast for ${active.product_name}`}><ResponsiveContainer width="100%" height="100%"><AreaChart data={active.daily_curve}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8e4" vertical={false} /><XAxis dataKey="date" tickFormatter={value => String(value).slice(5)} tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} /><Tooltip formatter={value => `${number(Number(value))} ${active.unit}`} /><Area type="monotone" dataKey="expected" stroke="#065f46" fill="#d1fae5" strokeWidth={2} /></AreaChart></ResponsiveContainer></div>
              <div className="grid gap-2 text-sm sm:grid-cols-2"><p>Current usable stock: <strong>{number(active.current_inventory)} {active.unit}</strong></p><p>Estimated stockout: <strong>{active.expected_stockout_date ?? "Beyond forecast period"}</strong></p><p>Backtest MAE: <strong>{number(active.mae)}</strong></p><p>Backtest WAPE: <strong>{active.wape === null ? "—" : `${number(Number(active.wape) * 100)}%`}</strong></p></div>
            </>}{active.notes.map((note, index) => <p key={index} className="text-xs text-slate-500">{note}</p>)}</section>}
        </div></>}
    </main>
  </div>;
}
