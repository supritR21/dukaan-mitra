"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, Boxes, IndianRupee, MessageCircleMore, PackageX, Send, Sparkles, TrendingUp, Wallet } from "lucide-react";
import { Area, AreaChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { businessApi } from "@/lib/api-client";
import { type BusinessLanguage, translate } from "@/lib/business-i18n";

export type BusinessSummary = {
  start_date: string; end_date: string; revenue: string; cost_of_goods_sold: string;
  gross_profit: string; operating_expenses: string; net_operating_profit: string | null;
  cash_collected: string; customer_repayments: string; customer_credit_outstanding: string;
  inventory_value: string; purchase_payments: string; net_cash_flow: string;
  top_selling_products: { product_id: string; name: string; quantity: string; revenue: string }[];
  most_profitable_products: { product_id: string; name: string; gross_profit: string }[];
  expense_breakdown: { category: string; amount: string }[];
  daily_trend: { date: string; revenue: string; gross_profit: string; sales_count: number }[];
};

export type InventoryAlerts = {
  low_stock: { product_id: string; name: string; quantity: string; minimum_stock: string; unit: string }[];
  expiring: { id: string; product_name: string; remaining_quantity: string; expiry_date: string }[];
  slow_moving: { product_id: string; name: string; quantity: string; unit: string }[];
};

type RecentSale = { id: string; total_amount: string; occurred_at: string; status: string; source: string };
const money = (value: string | number) => new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(Number(value));

function Metric({ label, value, icon: Icon, hint, tone = "normal" }: { label: string; value: string; icon: typeof IndianRupee; hint?: string; tone?: "normal" | "warning" }) {
  return <div className="dm-card min-w-0 p-5">
    <div className="flex items-start justify-between gap-2"><p className="text-xs font-semibold leading-5 text-[#64748b]">{label}</p><span className={`flex size-9 shrink-0 items-center justify-center rounded-xl ${tone === "warning" ? "bg-[#fff4e3] text-[#d97706]" : "bg-[#eaf7ef] text-[#065f46]"}`}><Icon size={18} aria-hidden="true" /></span></div>
    <p className="mt-4 truncate text-[clamp(1.35rem,2vw,1.75rem)] font-extrabold tracking-tight tabular-nums" title={value}>{value}</p>
    {hint && <p className="mt-2 text-xs text-[#64748b]">{hint}</p>}
  </div>;
}

export function SalesChart({ summary, language }: { summary: BusinessSummary; language: BusinessLanguage }) {
  const t = (text: string) => translate(language, text);
  const points = summary.daily_trend.map(row => ({ date: row.date.slice(5), revenue: Number(row.revenue), profit: Number(row.gross_profit) }));
  return <section className="dm-card min-w-0 p-5 md:p-6">
    <div className="flex flex-wrap items-center justify-between gap-2"><div><p className="dm-eyebrow">Performance</p><h2 className="mt-1 text-lg font-bold">{t("Sales trend")}</h2></div><span className="text-xs text-[#64748b]">{summary.start_date} – {summary.end_date}</span></div>
    {points.length ? <div className="mt-5 h-64 w-full" role="img" aria-label={`${t("Sales trend")}: ${points.length} days, revenue and gross profit`}>
      <ResponsiveContainer width="100%" height="100%"><AreaChart data={points} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
        <defs><linearGradient id="sales-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="5%" stopColor="#10b981" stopOpacity={0.2} /><stop offset="95%" stopColor="#10b981" stopOpacity={0} /></linearGradient></defs>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8e4" vertical={false} />
        <XAxis dataKey="date" tick={{ fontSize: 11, fill: "#64748b" }} minTickGap={20} axisLine={false} tickLine={false} /><YAxis tick={{ fontSize: 11, fill: "#64748b" }} tickFormatter={value => `₹${money(value)}`} axisLine={false} tickLine={false} />
        <Tooltip contentStyle={{ border: "1px solid #e2e8e4", borderRadius: 12, boxShadow: "0 12px 30px rgba(23,43,36,.08)" }} formatter={value => `₹${money(Number(value))}`} />
        <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
        <Area name={t("Revenue")} type="monotone" dataKey="revenue" stroke="#065f46" strokeWidth={2.5} fill="url(#sales-fill)" />
        <Area name={t("Gross profit")} type="monotone" dataKey="profit" stroke="#d97706" strokeWidth={2} fill="none" />
      </AreaChart></ResponsiveContainer>
    </div> : <p className="mt-8 text-sm text-[#64748b]">{t("No sales in this period.")}</p>}
  </section>;
}

export function BusinessDashboard({ shopId, today, month, range, alerts, language }: {
  shopId: string; today: BusinessSummary; month: BusinessSummary; range: BusinessSummary;
  alerts: InventoryAlerts; language: BusinessLanguage;
}) {
  const t = (text: string) => translate(language, text);
  const base = `/shops/${shopId}/operations`;
  const [prompt, setPrompt] = useState("");
  const recent = useQuery({ queryKey: ["dashboard-recent-sales", shopId], queryFn: () => businessApi<RecentSale[]>(`/shops/${shopId}/sales?limit=5&offset=0`) });
  const suggestions = language === "hi" ? ["आज की बिक्री बताओ", "कौन सा सामान कम है?", "अगले हफ्ते क्या खरीदूँ?"] : ["How were sales today?", "What is low in stock?", "What should I buy next week?"];
  function askAssistant(event?: FormEvent, suggestion?: string) {
    event?.preventDefault();
    const value = (suggestion ?? prompt).trim();
    window.dispatchEvent(new CustomEvent("dukaan:open-assistant", { detail: { prompt: value } }));
    setPrompt("");
  }
  const signals = [
    ...(alerts.low_stock.length ? [{ key: "low", icon: PackageX, title: `${alerts.low_stock.length} ${t("Low-stock products").toLowerCase()}`, description: alerts.low_stock.slice(0, 2).map(item => item.name).join(", "), href: `${base}/inventory`, tone: "amber" }] : []),
    ...(alerts.expiring.length ? [{ key: "expiry", icon: AlertTriangle, title: `${alerts.expiring.length} ${t("Expiring soon").toLowerCase()}`, description: alerts.expiring.slice(0, 2).map(item => item.product_name).join(", "), href: `${base}/inventory`, tone: "amber" }] : []),
    ...(Number(today.customer_credit_outstanding) > 0 ? [{ key: "credit", icon: Wallet, title: t("Outstanding udhaar"), description: `₹${money(today.customer_credit_outstanding)} ${language === "hi" ? "ग्राहकों से लेना है" : "to collect from customers"}`, href: `${base}/credit`, tone: "green" }] : []),
  ];
  return <div className="space-y-5">
    <section className="relative overflow-hidden rounded-[24px] bg-[#065f46] p-6 text-white shadow-[0_20px_40px_rgba(6,95,70,.13)] md:p-8">
      <div className="pointer-events-none absolute -right-14 -top-28 size-80 rounded-full border border-white/10" />
      <div className="pointer-events-none absolute -right-6 -top-8 size-56 rounded-full border border-white/10" />
      <div className="relative grid gap-6 lg:grid-cols-[.75fr_1.25fr] lg:items-center"><div><p className="flex items-center gap-2 text-xs font-bold uppercase tracking-widest text-[#a7e8c0]"><Sparkles size={15} /> {language === "hi" ? "आपका व्यापार सहायक" : "Your business assistant"}</p><h2 className="mt-3 text-2xl font-extrabold leading-tight md:text-3xl">{language === "hi" ? "आज दुकान के बारे में क्या जानना है?" : "What can we work on today?"}</h2><p className="mt-3 text-sm leading-6 text-[#d3ecdc]">{language === "hi" ? "बिक्री, स्टॉक, उधार या अगली खरीद के बारे में पूछें।" : "Ask about sales, stock, credit or your next purchase."}</p></div><div><form onSubmit={askAssistant} className="flex items-center gap-2 rounded-2xl bg-white p-2 shadow-lg"><MessageCircleMore size={20} className="ml-2 shrink-0 text-[#065f46]" /><input aria-label={language === "hi" ? "सहायक से पूछें" : "Ask the business assistant"} value={prompt} onChange={event => setPrompt(event.target.value)} placeholder={language === "hi" ? "यहाँ सवाल लिखें या बोलकर लिखें…" : "Type or dictate a question…"} className="min-w-0 flex-1 bg-transparent px-2 py-2 text-sm text-[#172b24] outline-none placeholder:text-[#64748b]" /><button type="submit" aria-label="Open assistant" className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-[#10b981] text-white hover:bg-[#059669]"><Send size={17} /></button></form><div className="mt-3 flex flex-wrap gap-2">{suggestions.map(item => <button type="button" key={item} onClick={() => askAssistant(undefined, item)} className="rounded-full border border-white/25 px-3 py-1.5 text-xs font-semibold text-white hover:bg-white/10">{item}</button>)}</div></div></div>
    </section>

    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      <Metric label={t("Today’s sales")} value={`₹${money(today.revenue)}`} icon={IndianRupee} hint={language === "hi" ? "आज की दर्ज बिक्री" : "Recorded today"} />
      <Metric label={t("Today’s gross profit")} value={`₹${money(today.gross_profit)}`} icon={TrendingUp} hint={language === "hi" ? "बिक्री से सकल लाभ" : "From today's sales"} />
      <Metric label={t("Monthly expenses")} value={`₹${money(month.operating_expenses)}`} icon={Wallet} hint={language === "hi" ? "इस महीने" : "This month"} />
      <Metric label={t("Outstanding udhaar")} value={`₹${money(today.customer_credit_outstanding)}`} icon={Wallet} />
      <Metric label={t("Inventory value")} value={`₹${money(today.inventory_value)}`} icon={Boxes} />
      <Metric label={t("Low-stock products")} value={String(alerts.low_stock.length)} icon={PackageX} tone={alerts.low_stock.length ? "warning" : "normal"} />
    </div>

    <div className="grid gap-5 xl:grid-cols-[minmax(0,1.7fr)_minmax(280px,1fr)]">
      <SalesChart summary={range} language={language} />
      <section className="dm-card p-5 md:p-6"><div className="flex items-start justify-between gap-3"><div><p className="dm-eyebrow">On the shelf</p><h2 className="mt-1 text-lg font-bold">{t("Top-selling products")}</h2></div><Link href={`${base}/reports`} className="rounded-lg p-2 text-[#065f46] hover:bg-[#eaf7ef]" aria-label="View reports"><ArrowRight size={18} /></Link></div>
        {range.top_selling_products.length ? <ol className="mt-5 space-y-1">{range.top_selling_products.slice(0, 5).map((row, index) => <li key={row.product_id} className="flex items-center gap-3 border-b border-[#edf1ed] py-3 text-sm last:border-0"><span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-[#eaf7ef] text-xs font-bold text-[#065f46]">{index + 1}</span><span className="min-w-0 flex-1 truncate font-semibold">{row.name}</span><span className="tabular-nums text-[#64748b]">{row.quantity}</span></li>)}</ol> : <p className="mt-6 text-sm text-[#64748b]">{t("No products in this period.")}</p>}
      </section>
    </div>
    <div className="grid gap-5 xl:grid-cols-2">
      <section className="dm-card p-5 md:p-6"><div className="flex items-center justify-between gap-3"><div><p className="dm-eyebrow">From your records</p><h2 className="mt-1 text-lg font-bold">{language === "hi" ? "ध्यान देने योग्य बातें" : "Needs your attention"}</h2></div><Link href={`${base}/inventory`} className="text-xs font-bold text-[#065f46]">Inventory <ArrowRight size={14} className="inline" /></Link></div>{signals.length ? <div className="mt-5 space-y-2">{signals.map(item => <Link key={item.key} href={item.href} className="flex items-center gap-3 rounded-xl border border-[#e2e8e4] p-3 transition-colors hover:bg-[#f8faf7]"><span className={`flex size-9 shrink-0 items-center justify-center rounded-lg ${item.tone === "amber" ? "bg-[#fff4e3] text-[#d97706]" : "bg-[#eaf7ef] text-[#065f46]"}`}><item.icon size={17} /></span><span className="min-w-0 flex-1"><strong className="block text-sm">{item.title}</strong><span className="block truncate text-xs text-[#64748b]">{item.description}</span></span><ArrowRight size={15} className="text-[#64748b]" /></Link>)}</div> : <p className="mt-5 text-sm text-[#64748b]">{t("No alerts right now.")}</p>}</section>
      <section className="dm-card p-5 md:p-6"><div className="flex items-center justify-between gap-3"><div><p className="dm-eyebrow">Activity</p><h2 className="mt-1 text-lg font-bold">{language === "hi" ? "हाल की बिक्री" : "Recent sales"}</h2></div><Link href={`${base}/sales`} className="text-xs font-bold text-[#065f46]">View all <ArrowRight size={14} className="inline" /></Link></div>{recent.isLoading ? <div className="mt-5 space-y-3">{[1,2,3].map(item => <div key={item} className="dm-skeleton h-12" />)}</div> : recent.isError ? <p className="mt-5 text-sm text-[#dc2626]">Could not load recent sales.</p> : recent.data?.length ? <div className="mt-5">{recent.data.map(sale => <div key={sale.id} className="flex items-center justify-between gap-4 border-b border-[#edf1ed] py-3 text-sm last:border-0"><span><strong className="block capitalize">{sale.source === "import" ? "Imported sale" : "Sale"}</strong><span className="text-xs text-[#64748b]">{new Date(sale.occurred_at).toLocaleDateString("en-IN", { day: "numeric", month: "short" })} · {sale.status}</span></span><strong className="tabular-nums">₹{money(sale.total_amount)}</strong></div>)}</div> : <p className="mt-5 text-sm text-[#64748b]">No sales recorded yet.</p>}</section>
    </div>
  </div>;
}
