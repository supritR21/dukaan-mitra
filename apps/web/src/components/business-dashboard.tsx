"use client";

import Link from "next/link";
import { AlertTriangle, ArrowRight, IndianRupee, PackageX, TrendingUp, Wallet } from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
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

const money = (value: string | number) => new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(Number(value));

function Metric({ label, value, icon: Icon, hint }: { label: string; value: string; icon: typeof IndianRupee; hint?: string }) {
  return <div className="rounded-2xl border border-teal-100 bg-white p-5 shadow-sm">
    <div className="flex items-center justify-between gap-3 text-sm text-slate-600"><span>{label}</span><Icon size={20} aria-hidden="true" className="text-teal-700" /></div>
    <p className="mt-3 text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">{value}</p>
    {hint && <p className="mt-2 text-xs text-slate-500">{hint}</p>}
  </div>;
}

export function SalesChart({ summary, language }: { summary: BusinessSummary; language: BusinessLanguage }) {
  const t = (text: string) => translate(language, text);
  const points = summary.daily_trend.map(row => ({ date: row.date.slice(5), revenue: Number(row.revenue), profit: Number(row.gross_profit) }));
  return <div className="rounded-2xl border border-teal-100 bg-white p-5 shadow-sm">
    <h2 className="text-lg font-bold">{t("Sales trend")}</h2>
    {points.length ? <div className="mt-5 h-64 w-full" role="img" aria-label={`${t("Sales trend")}: ${points.length} days`}>
      <ResponsiveContainer width="100%" height="100%"><AreaChart data={points} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
        <defs><linearGradient id="sales-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="5%" stopColor="#0f766e" stopOpacity={0.3} /><stop offset="95%" stopColor="#0f766e" stopOpacity={0} /></linearGradient></defs>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
        <XAxis dataKey="date" tick={{ fontSize: 11 }} minTickGap={20} /><YAxis tick={{ fontSize: 11 }} tickFormatter={value => `₹${money(value)}`} />
        <Tooltip formatter={value => `₹${money(Number(value))}`} />
        <Area name={t("Revenue")} type="monotone" dataKey="revenue" stroke="#0f766e" strokeWidth={2} fill="url(#sales-fill)" />
      </AreaChart></ResponsiveContainer>
    </div> : <p className="mt-8 text-sm text-slate-500">{t("No sales in this period.")}</p>}
  </div>;
}

export function BusinessDashboard({ shopId, today, month, range, alerts, language }: {
  shopId: string; today: BusinessSummary; month: BusinessSummary; range: BusinessSummary;
  alerts: InventoryAlerts; language: BusinessLanguage;
}) {
  const t = (text: string) => translate(language, text);
  const base = `/shops/${shopId}/operations`;
  return <div className="space-y-6">
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      <Metric label={t("Today’s sales")} value={`₹${money(today.revenue)}`} icon={IndianRupee} />
      <Metric label={t("Today’s gross profit")} value={`₹${money(today.gross_profit)}`} icon={TrendingUp} />
      <Metric label={t("Monthly expenses")} value={`₹${money(month.operating_expenses)}`} icon={Wallet} />
      <Metric label={t("Outstanding udhaar")} value={`₹${money(today.customer_credit_outstanding)}`} icon={Wallet} />
      <Metric label={t("Low-stock products")} value={String(alerts.low_stock.length)} icon={PackageX} />
      <Metric label={t("Expiring soon")} value={String(alerts.expiring.length)} icon={AlertTriangle} />
    </div>
    <div className="grid gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(260px,1fr)]"><SalesChart summary={range} language={language} />
      <section className="rounded-2xl border border-teal-100 bg-white p-5 shadow-sm"><h2 className="text-lg font-bold">{t("Top-selling products")}</h2>
        {range.top_selling_products.length ? <ol className="mt-4 space-y-3">{range.top_selling_products.slice(0, 5).map((row, index) => <li key={row.product_id} className="flex items-center gap-3 text-sm"><span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-teal-50 font-bold text-teal-800">{index + 1}</span><span className="min-w-0 flex-1 truncate">{row.name}</span><span className="font-semibold">{row.quantity}</span></li>)}</ol> : <p className="mt-4 text-sm text-slate-500">{t("No products in this period.")}</p>}
        <Link href={`${base}/reports`} className="mt-5 inline-flex items-center gap-1 text-sm font-semibold text-teal-800">{t("Reports")} <ArrowRight size={15} aria-hidden="true" /></Link>
      </section></div>
    <section className="rounded-2xl border border-amber-200 bg-amber-50 p-5"><div className="flex items-center justify-between gap-3"><h2 className="text-lg font-bold text-amber-950">{t("Stock alerts")}</h2><Link href={`${base}/inventory`} className="text-sm font-semibold text-teal-800">{t("Inventory")} →</Link></div>
      {alerts.low_stock.length || alerts.expiring.length ? <ul className="mt-4 grid gap-2 sm:grid-cols-2">{alerts.low_stock.slice(0, 4).map(row => <li key={`low-${row.product_id}`} className="rounded-xl bg-white p-3 text-sm"><strong>{row.name}</strong><span className="block text-amber-900">{t("Low-stock products")}: {row.quantity} {row.unit} / {row.minimum_stock}</span></li>)}{alerts.expiring.slice(0, 4).map(row => <li key={`expiry-${row.id}`} className="rounded-xl bg-white p-3 text-sm"><strong>{row.product_name}</strong><span className="block text-amber-900">{t("Expiring soon")}: {row.expiry_date} · {row.remaining_quantity}</span></li>)}</ul> : <p className="mt-3 text-sm text-amber-900">{t("No alerts right now.")}</p>}
    </section>
  </div>;
}
