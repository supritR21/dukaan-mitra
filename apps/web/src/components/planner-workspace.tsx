"use client";

import { FormEvent, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Calculator, Download, Sparkles, TrendingUp, Wallet, AlertTriangle } from "lucide-react";
import { businessApi, type Product, type Shop } from "@/lib/api-client";
import { ShopPageHeader } from "@/components/shop-page-header";

type PlanItem = { product_id: string; product_name: string; supplier_name: string; supplier_id: string;
  quantity: string; unit: string; investment: string; expected_revenue: string; expected_profit: string;
  expected_additional_sales: string; forecast_demand: string; current_inventory: string;
  pack_size: string; minimum_order_quantity: string; quoted_price: string; selling_price: string;
  lead_time_days: number; reason: string; shelf_life_days: number | null; unmet_milli: number };
type Plan = { id: string; status: "draft" | "approved" | "rejected"; budget: string;
  horizon_days: number; objective: string; created_at: string; solver_status: string;
  total_investment: string; remaining_budget: string; expected_revenue: string;
  expected_incremental_profit: string; expected_return_percent: string | null;
  items: PlanItem[]; exclusions: { product_id: string; product_name: string; reason: string }[];
  assumptions: string[] };
const money = (value: string) => `₹${new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(Number(value))}`;
const field = "mt-1 dm-input";

export function PlannerWorkspace({ shopId }: { shopId: string }) {
  const root = `/shops/${shopId}`;
  const client = useQueryClient();
  const shop = useQuery({ queryKey: ["planner-shop", shopId], queryFn: () => businessApi<Shop>(root) });
  const products = useQuery({ queryKey: ["planner-products", shopId], queryFn: () => businessApi<Product[]>(`${root}/products?limit=500`) });
  const latest = useQuery({ queryKey: ["purchase-plan", shopId], queryFn: () => businessApi<Plan | null>(`${root}/purchase-plans/latest`) });
  const [budget, setBudget] = useState<string | null>(null);
  const [horizon, setHorizon] = useState<number | null>(null);
  const [objective, setObjective] = useState<string | null>(null);
  const [essential, setEssential] = useState<string[]>([]);
  const [capacities, setCapacities] = useState<Record<string, string>>({});
  const [shelfLives, setShelfLives] = useState<Record<string, string>>({});
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const plan = latest.data;
  const hindi = shop.data?.preferred_language === "hi";
  const hasEdits = Boolean(plan?.status === "draft" && Object.keys(edits).length);
  const preview = plan?.items.reduce((sum, item) => {
    const quantity = Math.max(0, Number(edits[item.product_id] ?? item.quantity) || 0);
    const extraSales = Math.min(quantity, item.unmet_milli / 1000);
    return { investment: sum.investment + quantity * Number(item.quoted_price),
      revenue: sum.revenue + extraSales * Number(item.selling_price) };
  }, { investment: 0, revenue: 0 });
  const investment = hasEdits ? (preview?.investment ?? 0) : Number(plan?.total_investment ?? 0);
  const remaining = hasEdits ? Number(plan?.budget ?? 0) - investment : Number(plan?.remaining_budget ?? 0);
  const allocation = plan?.items.map(item => ({ name: item.product_name, amount: Number(edits[item.product_id] ?? item.quantity) * Number(item.quoted_price) })).sort((a, b) => b.amount - a.amount) ?? [];

  function exportPlan() {
    if (!plan) return;
    const rows = [
      ["Product", "Supplier", "Quantity", "Unit", "Investment", "Expected demand", "Expected revenue", "Expected profit", "Reason"],
      ...plan.items.map(item => [item.product_name, item.supplier_name, edits[item.product_id] ?? item.quantity, item.unit, item.investment, item.forecast_demand, item.expected_revenue, item.expected_profit, item.reason]),
    ];
    const csv = rows.map(row => row.map(value => `"${String(value).replaceAll('"', '""')}"`).join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url; link.download = `dukaanmitra-plan-${plan.id}.csv`; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function generate(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const result = await businessApi<Plan>(`${root}/purchase-plans/generate`, {
        method: "POST", body: JSON.stringify({ budget: budget ?? plan?.budget ?? "10000", horizon_days: horizon ?? plan?.horizon_days ?? 7, objective: objective ?? plan?.objective ?? "profit",
          essential_product_ids: essential,
          storage_capacities: Object.fromEntries(Object.entries(capacities).filter(([, value]) => value !== "")),
          shelf_life_days: Object.fromEntries(Object.entries(shelfLives).filter(([, value]) => value !== "").map(([key, value]) => [key, Number(value)])),
        }),
      });
      client.setQueryData(["purchase-plan", shopId], result);
      setEdits({});
    } catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); }
    finally { setBusy(false); }
  }

  async function decide(decision: "approve" | "reject") {
    if (!plan) return;
    setBusy(true); setError("");
    try {
      const changes = decision === "approve" ? plan.items.filter(item => edits[item.product_id] !== undefined &&
        edits[item.product_id] !== item.quantity).map(item => ({ product_id: item.product_id, quantity: edits[item.product_id] })) : [];
      const result = await businessApi<Plan>(`${root}/purchase-plans/${plan.id}/decision`, {
        method: "POST", body: JSON.stringify({ decision, edits: changes }),
      });
      client.setQueryData(["purchase-plan", shopId], result);
      setEdits({});
    } catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); }
    finally { setBusy(false); }
  }

  return <div className="min-h-screen bg-[#f8faf7] text-[#172b24]">
    <ShopPageHeader shopId={shopId} title={hindi ? "स्मार्ट खरीद योजना" : "Smart Purchase Planner"} subtitle={shop.data?.name ?? "Your shop"} icon={Calculator} active="planner" hindi={hindi} />
    <main className="mx-auto max-w-7xl space-y-5 p-4 md:p-6">
      <div className="relative overflow-hidden rounded-[24px] bg-[#065f46] p-6 text-white md:p-8"><div className="pointer-events-none absolute -right-10 -top-20 size-60 rounded-full border border-white/15" /><p className="flex items-center gap-2 text-xs font-bold uppercase tracking-widest text-[#a7e8c0]"><Sparkles size={15} /> {hindi ? "समझदारी से खरीदें" : "Plan with purpose"}</p><h2 className="mt-3 max-w-xl text-2xl font-extrabold leading-tight md:text-3xl">{hindi ? "अगली खरीद का बजट सही जगह लगाएँ।" : "Put your next purchase budget to work."}</h2><p className="mt-3 max-w-2xl text-sm leading-7 text-[#d6ecdf]">{hindi ? "सुझाव आपकी बिक्री, उपलब्ध स्टॉक और आपूर्तिकर्ताओं के दर्ज मूल्यों पर आधारित हैं। योजना देखने या मंज़ूर करने से ऑर्डर नहीं होता।" : "Recommendations use your sales history, available stock and supplier quotes. Every plan is saved for review; generating or approving a plan does not place an order."}</p></div>
      <form onSubmit={generate} className="dm-card space-y-4 p-5 md:p-6"><div><p className="dm-eyebrow">{hindi ? "आपकी जानकारी" : "Your inputs"}</p><h2 className="mt-1 text-lg font-bold">{hindi ? "खरीद योजना बनाएँ" : "Build a purchase plan"}</h2><p className="mt-1 text-sm text-slate-600">{hindi ? "बजट और अभी का सबसे ज़रूरी लक्ष्य चुनें।" : "Set a budget and the goal that matters most right now."}</p></div>
        <div className="grid gap-3 sm:grid-cols-3"><label className="text-sm font-medium">{hindi ? "बजट" : "Budget"} (₹)<input required type="number" min="0.01" max="10000000" step="0.01" value={budget ?? plan?.budget ?? "10000"} onChange={event => setBudget(event.target.value)} className={field} /></label><label className="text-sm font-medium">{hindi ? "अवधि" : "Horizon"}<select value={horizon ?? plan?.horizon_days ?? 7} onChange={event => setHorizon(Number(event.target.value))} className={field}><option value={7}>7 days</option><option value={14}>14 days</option><option value={30}>30 days</option></select></label><label className="text-sm font-medium">{hindi ? "लक्ष्य" : "Objective"}<select value={objective ?? plan?.objective ?? "profit"} onChange={event => setObjective(event.target.value)} className={field}><option value="profit">Expected profit</option><option value="revenue">Expected revenue</option><option value="essential">Essential availability</option><option value="low_risk">Lower overstock risk</option></select></label></div>
        <details className="rounded-xl border border-slate-200 p-3"><summary className="cursor-pointer text-sm font-semibold">{hindi ? "ज़रूरी उत्पाद और सीमाएँ" : "Essential products and limits"}</summary><p className="mt-2 text-xs text-slate-500">Essential products use their catalog minimum stock. Capacity is total units you can store. Shelf life limits demand that can be served after delivery.</p><div className="mt-3 max-h-60 space-y-2 overflow-auto">{products.data?.filter(item => item.active !== false).map(product => <div key={product.id} className="grid items-center gap-2 rounded-lg border border-slate-100 p-2 text-sm sm:grid-cols-[minmax(0,1fr)_100px_120px_120px]"><span className="font-medium">{product.name} <span className="text-xs text-slate-500">({product.unit})</span></span><label className="flex items-center gap-2"><input type="checkbox" checked={essential.includes(product.id)} onChange={event => setEssential(current => event.target.checked ? [...current, product.id] : current.filter(id => id !== product.id))} /> Essential</label><input aria-label={`${product.name} storage capacity`} type="number" min="0" step="0.001" placeholder="Capacity" value={capacities[product.id] ?? ""} onChange={event => setCapacities(current => ({ ...current, [product.id]: event.target.value }))} className={field} /><input aria-label={`${product.name} shelf life days`} type="number" min="1" max="365" placeholder="Shelf days" value={shelfLives[product.id] ?? ""} onChange={event => setShelfLives(current => ({ ...current, [product.id]: event.target.value }))} className={field} /></div>)}</div></details>
        <button disabled={busy} className="dm-button">{busy ? "Optimizing…" : plan ? "Recalculate plan" : hindi ? "योजना बनाएँ" : "Generate plan"}</button>{error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      </form>
      {latest.isLoading && <p className="text-sm text-slate-500">Loading saved plan…</p>}
      {latest.isError && <p role="alert" className="text-sm text-red-700">{String(latest.error)}</p>}
      {!latest.isLoading && !plan && <p className="rounded-2xl border border-slate-200 bg-white p-6 text-sm text-slate-600">No purchase plan has been saved for this shop yet.</p>}
      {plan && <section className="dm-card space-y-5 p-5 md:p-6"><div className="flex flex-wrap items-center justify-between gap-3"><div><p className="dm-eyebrow">Saved recommendation</p><h2 className="mt-1 text-xl font-extrabold">Latest plan</h2><p className="mt-1 text-xs text-slate-500">{new Date(plan.created_at).toLocaleString("en-IN")} · {plan.horizon_days} days · {plan.objective.replaceAll("_", " ")} · solver {plan.solver_status}</p></div><div className="flex items-center gap-2"><span className="rounded-full bg-[#eaf7ef] px-3 py-1.5 text-xs font-bold capitalize text-[#065f46]">{plan.status}</span><button type="button" onClick={exportPlan} className="dm-button-secondary"><Download size={15} /> Export CSV</button></div></div>
        {hasEdits && <p className="text-xs font-semibold text-amber-800">Preview includes your quantity edits. The server checks all constraints before approval.</p>}
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><div className="rounded-xl bg-[#eaf7ef] p-4"><Wallet size={18} className="text-[#065f46]" /><p className="mt-3 text-xs text-slate-600">Investment / budget</p><p className="mt-1 text-xl font-extrabold tabular-nums">{money(String(investment))} / {money(plan.budget)}</p></div><div className="rounded-xl bg-[#f8faf7] p-4"><Wallet size={18} className="text-[#065f46]" /><p className="mt-3 text-xs text-slate-600">Budget left</p><p className="mt-1 text-xl font-extrabold tabular-nums">{money(String(remaining))}</p></div><div className="rounded-xl bg-[#f8faf7] p-4"><TrendingUp size={18} className="text-[#065f46]" /><p className="mt-3 text-xs text-slate-600">Expected additional revenue</p><p className="mt-1 text-xl font-extrabold tabular-nums">{money(hasEdits ? String(preview?.revenue ?? 0) : plan.expected_revenue)}</p></div><div className="rounded-xl bg-[#fff4e3] p-4"><TrendingUp size={18} className="text-[#d97706]" /><p className="mt-3 text-xs text-slate-600">Expected incremental profit</p><p className="mt-1 text-xl font-extrabold tabular-nums">{money(hasEdits ? String((preview?.revenue ?? 0) - investment) : plan.expected_incremental_profit)}</p></div></div>
        <div className="grid gap-5 border-b border-[#e2e8e4] pb-5 lg:grid-cols-[1fr_1fr]"><div><div className="flex items-center justify-between text-xs font-semibold"><span>Budget allocation</span><span className="tabular-nums">{Math.min(100, Math.max(0, Number(plan.budget) ? investment / Number(plan.budget) * 100 : 0)).toFixed(0)}% invested</span></div><div className="mt-3 h-3 overflow-hidden rounded-full bg-[#eaf7ef]"><div className="h-full rounded-full bg-[#10b981]" style={{ width: `${Math.min(100, Math.max(0, Number(plan.budget) ? investment / Number(plan.budget) * 100 : 0))}%` }} /></div><p className="mt-2 text-xs text-[#64748b]">Remaining: {money(String(remaining))}</p></div><div><p className="text-xs font-semibold">Allocation by product</p><div className="mt-2 space-y-2">{allocation.slice(0, 4).map(item => <div key={item.name} className="flex items-center gap-2 text-xs"><span className="w-28 truncate">{item.name}</span><span className="h-2 min-w-4 flex-1 overflow-hidden rounded-full bg-[#eaf7ef]"><span className="block h-full bg-[#065f46]" style={{ width: `${investment ? item.amount / investment * 100 : 0}%` }} /></span><strong className="w-20 text-right tabular-nums">{money(String(item.amount))}</strong></div>)}</div></div></div>
        <div><div className="flex items-center justify-between gap-2"><div><h3 className="text-lg font-bold">Recommended products</h3><p className="mt-1 text-xs text-[#64748b]">Edit quantities in a draft, then approve to save the checked values.</p></div>{plan.expected_return_percent !== null && <span className="rounded-full bg-[#eaf7ef] px-3 py-1 text-xs font-bold text-[#065f46]">Estimated return {Number(plan.expected_return_percent).toFixed(1)}%</span>}</div><div className="mt-4 overflow-x-auto rounded-xl border border-[#e2e8e4]"><table className="dm-table min-w-[980px]"><thead><tr><th>Product</th><th>Supplier</th><th>Buy quantity</th><th>Expected demand</th><th>Investment</th><th>Extra sales</th><th>Expected profit</th></tr></thead><tbody>{plan.items.map(item => <tr key={item.product_id} className="align-top"><td><strong>{item.product_name}</strong><p className="mt-1 max-w-56 text-xs font-normal leading-5 text-[#64748b]">{item.reason}</p>{item.shelf_life_days !== null && item.shelf_life_days < plan.horizon_days && <span className="mt-2 inline-flex items-center gap-1 rounded-full bg-[#fff4e3] px-2 py-1 text-[10px] font-bold text-[#9a5b00]"><AlertTriangle size={11} /> Check shelf life</span>}</td><td>{item.supplier_name}<span className="mt-1 block text-xs text-[#64748b]">{item.lead_time_days} day lead · {item.pack_size} pack · {item.minimum_order_quantity} min</span></td><td>{plan.status === "draft" ? <input aria-label={`Buy quantity for ${item.product_name}`} type="number" min="0" step="0.001" value={edits[item.product_id] ?? item.quantity} onChange={event => setEdits(current => ({ ...current, [item.product_id]: event.target.value }))} className="dm-input max-w-28" /> : item.quantity} {item.unit}</td><td>{item.forecast_demand} {item.unit}</td><td>{money(item.investment)}</td><td>{item.expected_additional_sales} {item.unit}</td><td>{money(item.expected_profit)}</td></tr>)}</tbody></table></div>{plan.items.length === 0 && <p className="py-4 text-sm text-slate-500">No purchase is expected to add value under these constraints.</p>}</div>
        {plan.status === "draft" && <div className="flex flex-wrap gap-2"><button type="button" onClick={() => decide("approve")} disabled={busy} className="dm-button">Approve saved plan</button><button type="button" onClick={() => decide("reject")} disabled={busy} className="dm-button-secondary">Reject plan</button><p className="self-center text-xs text-slate-500">Quantity edits are checked against pack, minimum, storage, demand and budget limits. Approval does not place orders.</p></div>}
        <div className="grid gap-4 md:grid-cols-2"><div><h3 className="font-semibold">Why other products were skipped</h3><ul className="mt-2 space-y-2 text-xs text-slate-600">{plan.exclusions.slice(0, 30).map(item => <li key={item.product_id}><strong>{item.product_name}:</strong> {item.reason}</li>)}</ul></div><div><h3 className="font-semibold">Assumptions</h3><ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-slate-600">{plan.assumptions.map(note => <li key={note}>{note}</li>)}</ul></div></div>
      </section>}
    </main>
  </div>;
}
