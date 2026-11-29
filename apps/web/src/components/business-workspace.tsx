"use client";

import { ChangeEvent, FormEvent, useEffect, useRef, useState } from "react";
import Link from "next/link";
import Papa from "papaparse";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, Bell, Boxes, Calculator, ChevronLeft, ChevronRight, CreditCard, LayoutDashboard, Menu, MessageCircle, Package, Plus, ReceiptText, Search, ShoppingCart, Store, TrendingUp, Truck, Users } from "lucide-react";
import { businessApi, businessHtml, type Product, type Shop } from "@/lib/api-client";
import { BusinessDashboard, SalesChart, type BusinessSummary, type InventoryAlerts } from "@/components/business-dashboard";
import { translate, type BusinessLanguage } from "@/lib/business-i18n";
import { type BusinessSection } from "@/lib/business-sections";

type Category = { id: string; name: string };
type Supplier = { id: string; name: string; phone: string | null };
type Customer = { id: string; name: string; phone: string | null };
type Batch = { id: string; product_id: string; remaining_quantity: string; unit_cost: string; expiry_date: string | null };
type Stock = { product_id: string; name: string; sku: string; unit: string; quantity: string; minimum_stock: string; inventory_value: string; average_unit_cost: string | null; low_stock: boolean };
type Sale = { id: string; total_amount: string; occurred_at: string; status: string; source: string; customer_id: string | null };
type Expense = { id: string; category: string; amount: string; note: string | null; occurred_at: string; reversed_at: string | null };
type Purchase = { id: string; supplier_id: string; total_amount: string; status: string; created_at: string };
type Balance = { customer_id: string; customer_name: string; outstanding: string };
type Statement = { customer_name: string; outstanding: string; transactions: { id: string; kind: string; amount_change: string; occurred_at: string }[] };
type Quote = { supplier_id: string; supplier_name: string; quoted_price: string; minimum_order_quantity: string; pack_size: string; lead_time_days: number; quoted_at: string };
type Overdue = { customer_id: string; overdue_amount: string; oldest_due_at: string };
type Line = { product_id: string; quantity: string; unit_price: string; unit_cost: string; expiry_date: string };
const tabs = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "sales", label: "Sales", icon: ReceiptText },
  { id: "inventory", label: "Inventory", icon: Boxes },
  { id: "credit", label: "Customers & credit", icon: Users },
  { id: "expenses", label: "Expenses", icon: CreditCard },
  { id: "suppliers", label: "Suppliers", icon: Truck },
  { id: "purchases", label: "Purchases", icon: ShoppingCart },
  { id: "products", label: "Products", icon: Package },
  { id: "reports", label: "Reports", icon: BarChart3 },
] as const;
const input = "dm-input";
const button = "dm-button";
const secondary = "dm-button-secondary";
const lookupPageSize = 50;
const activityPageSize = 25;
const nextPage = <T,>(last: T[], pages: T[][], size: number) => last.length === size ? pages.length * size : undefined;
const emptyLine = (): Line => ({ product_id: "", quantity: "1", unit_price: "", unit_cost: "", expiry_date: "" });
const field = (form: FormData, name: string) => String(form.get(name) ?? "").trim();
const optional = (value: string) => value || null;
const productAliases = (value: string) => value.split(",").map(alias => alias.trim()).filter(Boolean);
const dateLabel = (value: string) => new Date(value).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
const stockCost = (value: string | null, unit?: string) => value === null ? "—" : `₹${Number(value).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}${unit ? ` / ${unit}` : ""}`;

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  if (/^(Add|Record|Receive|Adjust|Create|Import|Pay)/i.test(title) || /(जोड़ें|दर्ज करें|बनाएँ|प्राप्त करें|आयात करें|भुगतान करें)$/.test(title)) {
    return <details className="dm-card group p-5 md:p-6"><summary className="flex min-h-7 list-none items-center justify-between gap-3 text-lg font-bold tracking-tight [&::-webkit-details-marker]:hidden"><span>{title}</span><span className="flex size-8 items-center justify-center rounded-lg bg-[#eaf7ef] text-[#065f46] transition-transform group-open:rotate-45"><Plus size={17} /></span></summary><div className="mt-5 border-t border-[#e2e8e4] pt-5">{children}</div></details>;
  }
  return <section className="dm-card p-5 md:p-6"><h2 className="text-lg font-bold tracking-tight">{title}</h2><div className="mt-5">{children}</div></section>;
}

function MoreButton({ label, loading, onClick }: { label: string; loading: boolean; onClick: () => void }) {
  return <button type="button" disabled={loading} onClick={onClick} className={`${secondary} text-sm`}>{loading ? "Loading…" : label}</button>;
}

export function BusinessWorkspace({ shopId, section: tab }: { shopId: string; section: BusinessSection }) {
  const root = `/shops/${shopId}`;
  const queryClient = useQueryClient();
  const [selectedLanguage, setSelectedLanguage] = useState<BusinessLanguage | null>(null);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [navSearch, setNavSearch] = useState("");
  const [listSearch, setListSearch] = useState("");
  const [listSort, setListSort] = useState<"default" | "asc" | "desc">("default");
  const [quickSearchOpen, setQuickSearchOpen] = useState(false);
  const [quickSearchText, setQuickSearchText] = useState("");
  const quickSearchRef = useRef<HTMLInputElement>(null);
  const [statement, setStatement] = useState<Statement | null>(null);
  const [saleLines, setSaleLines] = useState<Line[]>([emptyLine()]);
  const [purchaseLines, setPurchaseLines] = useState<Line[]>([emptyLine()]);
  const [editingProduct, setEditingProduct] = useState<Product | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reportStart, setReportStart] = useState("");
  const [reportEnd, setReportEnd] = useState("");
  const [appliedStart, setAppliedStart] = useState("");
  const [appliedEnd, setAppliedEnd] = useState("");
  const [appliedCategory, setAppliedCategory] = useState("");
  const [reportCategory, setReportCategory] = useState("");
  const [priceProduct, setPriceProduct] = useState("");
  const queryPrefix = ["business", shopId];
  const needsCategories = tab === "overview" || tab === "reports" || tab === "products";
  const needsProducts = ["products", "inventory", "sales", "suppliers", "purchases"].includes(tab);
  const needsSuppliers = tab === "suppliers" || tab === "purchases";
  const needsCustomers = tab === "sales" || tab === "credit";
  const shopQuery = useQuery({ queryKey: [...queryPrefix, "shop"], queryFn: () => businessApi<Shop>(root) });
  const categoriesQuery = useQuery({ queryKey: [...queryPrefix, "categories"], queryFn: () => businessApi<Category[]>(`${root}/categories`), enabled: needsCategories });
  const productsQuery = useInfiniteQuery({ queryKey: [...queryPrefix, "products"], initialPageParam: 0,
    queryFn: ({ pageParam }) => businessApi<Product[]>(`${root}/products?limit=${lookupPageSize}&offset=${pageParam}`),
    getNextPageParam: (last, pages) => nextPage(last, pages, lookupPageSize), enabled: needsProducts });
  const suppliersQuery = useInfiniteQuery({ queryKey: [...queryPrefix, "suppliers"], initialPageParam: 0,
    queryFn: ({ pageParam }) => businessApi<Supplier[]>(`${root}/suppliers?limit=${lookupPageSize}&offset=${pageParam}`),
    getNextPageParam: (last, pages) => nextPage(last, pages, lookupPageSize), enabled: needsSuppliers });
  const customersQuery = useInfiniteQuery({ queryKey: [...queryPrefix, "customers"], initialPageParam: 0,
    queryFn: ({ pageParam }) => businessApi<Customer[]>(`${root}/customers?limit=${lookupPageSize}&offset=${pageParam}`),
    getNextPageParam: (last, pages) => nextPage(last, pages, lookupPageSize), enabled: needsCustomers });
  const batchesQuery = useInfiniteQuery({ queryKey: [...queryPrefix, "batches"], initialPageParam: 0,
    queryFn: ({ pageParam }) => businessApi<Batch[]>(`${root}/inventory/batches?limit=${lookupPageSize}&offset=${pageParam}`),
    getNextPageParam: (last, pages) => nextPage(last, pages, lookupPageSize), enabled: tab === "inventory" });
  const stockQuery = useQuery({ queryKey: [...queryPrefix, "stock"], queryFn: () => businessApi<Stock[]>(`${root}/inventory`), enabled: tab === "inventory" });
  const salesQuery = useInfiniteQuery({ queryKey: [...queryPrefix, "sales"], initialPageParam: 0,
    queryFn: ({ pageParam }) => businessApi<Sale[]>(`${root}/sales?limit=${activityPageSize}&offset=${pageParam}`),
    getNextPageParam: (last, pages) => nextPage(last, pages, activityPageSize), enabled: tab === "sales" });
  const expensesQuery = useInfiniteQuery({ queryKey: [...queryPrefix, "expenses"], initialPageParam: 0,
    queryFn: ({ pageParam }) => businessApi<Expense[]>(`${root}/expenses?limit=${activityPageSize}&offset=${pageParam}`),
    getNextPageParam: (last, pages) => nextPage(last, pages, activityPageSize), enabled: tab === "expenses" });
  const purchasesQuery = useInfiniteQuery({ queryKey: [...queryPrefix, "purchases"], initialPageParam: 0,
    queryFn: ({ pageParam }) => businessApi<Purchase[]>(`${root}/purchases?limit=${activityPageSize}&offset=${pageParam}`),
    getNextPageParam: (last, pages) => nextPage(last, pages, activityPageSize), enabled: tab === "purchases" });
  const balancesQuery = useInfiniteQuery({ queryKey: [...queryPrefix, "balances"], initialPageParam: 0,
    queryFn: ({ pageParam }) => businessApi<Balance[]>(`${root}/credit/balances?limit=${lookupPageSize}&offset=${pageParam}`),
    getNextPageParam: (last, pages) => nextPage(last, pages, lookupPageSize), enabled: tab === "credit" });
  const params = new URLSearchParams();
  if (appliedStart) params.set("start_date", appliedStart);
  if (appliedEnd) params.set("end_date", appliedEnd);
  if (appliedCategory) params.set("category_id", appliedCategory);
  const summaryQuery = useQuery({
    queryKey: [...queryPrefix, "summary", appliedStart, appliedEnd, appliedCategory],
    queryFn: () => businessApi<BusinessSummary>(`${root}/analytics/summary${params.size ? `?${params}` : ""}`),
    enabled: tab === "overview" || tab === "reports",
  });
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  const summaryIsToday = !appliedCategory && appliedStart === today && appliedEnd === today;
  const summaryIsMonth = !appliedCategory && (!appliedStart || appliedStart === `${today.slice(0, 7)}-01`)
    && (!appliedEnd || appliedEnd === today);
  const todayQuery = useQuery({
    queryKey: [...queryPrefix, "today", today],
    queryFn: () => businessApi<BusinessSummary>(`${root}/analytics/summary?start_date=${today}&end_date=${today}`),
    enabled: tab === "overview" && !summaryIsToday,
  });
  const monthQuery = useQuery({
    queryKey: [...queryPrefix, "month"], queryFn: () => businessApi<BusinessSummary>(`${root}/analytics/summary`),
    enabled: tab === "overview" && !summaryIsMonth,
  });
  const alertsQuery = useQuery({
    queryKey: [...queryPrefix, "alerts"], queryFn: () => businessApi<InventoryAlerts>(`${root}/inventory/alerts`),
    enabled: tab === "overview" || tab === "inventory",
  });
  const quotesQuery = useQuery({
    queryKey: [...queryPrefix, "quotes", priceProduct],
    queryFn: () => businessApi<Quote[]>(`${root}/supplier-prices?product_id=${priceProduct}`),
    enabled: tab === "suppliers" && Boolean(priceProduct),
  });
  const overdueQuery = useQuery({
    queryKey: [...queryPrefix, "overdue"], queryFn: () => businessApi<Overdue[]>(`${root}/credit/overdue`),
    enabled: tab === "credit",
  });
  const shop = shopQuery.data;
  const categories = categoriesQuery.data ?? [];
  const products = productsQuery.data?.pages.flat() ?? [];
  const suppliers = suppliersQuery.data?.pages.flat() ?? [];
  const customers = customersQuery.data?.pages.flat() ?? [];
  const batches = batchesQuery.data?.pages.flat() ?? [];
  const stock = stockQuery.data ?? [];
  const sales = salesQuery.data?.pages.flat() ?? [];
  const expenses = expensesQuery.data?.pages.flat() ?? [];
  const purchases = purchasesQuery.data?.pages.flat() ?? [];
  const balances = balancesQuery.data?.pages.flat() ?? [];
  const matches = (...values: (string | null | undefined)[]) => !listSearch || values.some(value => value?.toLocaleLowerCase().includes(listSearch.toLocaleLowerCase()));
  function orderRows<T>(rows: T[], key: (row: T) => string): T[] {
    if (listSort === "default") return rows;
    return [...rows].sort((left, right) => listSort === "asc" ? key(left).localeCompare(key(right)) : key(right).localeCompare(key(left)));
  }
  const summary = summaryQuery.data;
  const periodDays = summary ? Math.round((Date.parse(`${summary.end_date}T00:00:00Z`) - Date.parse(`${summary.start_date}T00:00:00Z`)) / 86400000) + 1 : 0;
  const previousEnd = summary ? new Date(Date.parse(`${summary.start_date}T00:00:00Z`) - 86400000).toISOString().slice(0, 10) : "";
  const previousStart = summary ? new Date(Date.parse(`${summary.start_date}T00:00:00Z`) - periodDays * 86400000).toISOString().slice(0, 10) : "";
  const previousSummaryQuery = useQuery({
    queryKey: [...queryPrefix, "previous-summary", previousStart, previousEnd, appliedCategory],
    queryFn: () => businessApi<BusinessSummary>(`${root}/analytics/summary?start_date=${previousStart}&end_date=${previousEnd}${appliedCategory ? `&category_id=${appliedCategory}` : ""}`),
    enabled: tab === "reports" && Boolean(summary),
  });
  const todaySummary = summaryIsToday ? summary : todayQuery.data;
  const month = summaryIsMonth ? summary : monthQuery.data;
  const language = selectedLanguage ?? (shop?.preferred_language === "hi" ? "hi" : "en");
  const t = (text: string) => translate(language, text);
  const queries = [shopQuery, ...(needsCategories ? [categoriesQuery] : []), ...(needsProducts ? [productsQuery] : []),
    ...(needsSuppliers ? [suppliersQuery] : []), ...(needsCustomers ? [customersQuery] : []),
    ...(tab === "inventory" ? [batchesQuery, stockQuery] : []),
    ...(tab === "sales" ? [salesQuery] : []), ...(tab === "expenses" ? [expensesQuery] : []),
    ...(tab === "purchases" ? [purchasesQuery] : []), ...(tab === "credit" ? [balancesQuery] : []),
    ...(tab === "overview" || tab === "reports" ? [summaryQuery] : []),
    ...(tab === "overview" && !summaryIsToday ? [todayQuery] : []),
    ...(tab === "overview" ? [alertsQuery] : []),
    ...(tab === "overview" && !summaryIsMonth ? [monthQuery] : [])];
  const loading = queries.some(query => query.isPending);
  const queryError = [...queries, ...(tab === "inventory" ? [alertsQuery] : []),
    ...(tab === "credit" ? [overdueQuery] : []),
    ...(tab === "suppliers" && priceProduct ? [quotesQuery] : [])].find(query => query.error)?.error
    ?? null;

  useEffect(() => {
    const saved = window.localStorage.getItem(`dukaan-language-${shopId}`);
    if (saved === "en" || saved === "hi") Promise.resolve().then(() => setSelectedLanguage(saved));
  }, [shopId]);
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 5500);
    return () => window.clearTimeout(timer);
  }, [notice]);
  useEffect(() => {
    if (quickSearchOpen) quickSearchRef.current?.focus();
  }, [quickSearchOpen]);

  async function refresh() {
    await queryClient.invalidateQueries({ queryKey: queryPrefix });
  }

  async function write<T>(path: string, body?: object, method = "POST", once = false): Promise<T> {
    return businessApi<T>(path, {
      method,
      headers: once ? { "Idempotency-Key": crypto.randomUUID() } : undefined,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  }

  async function perform(action: () => Promise<unknown>, success: string, form?: HTMLFormElement) {
    setBusy(true); setError(""); setNotice("");
    try {
      await action();
      form?.reset();
      await refresh();
      setNotice(t(success));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The operation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function confirmPerform(action: () => Promise<unknown>, success: string) {
    if (!window.confirm(language === "hi" ? "इस कार्रवाई से दुकान के रिकॉर्ड बदलेंगे। आगे बढ़ें?" : "This action will update your shop records. Continue?")) return;
    await perform(action, success);
  }

  function updateLine(setter: React.Dispatch<React.SetStateAction<Line[]>>, index: number, key: keyof Line, value: string) {
    setter(current => current.map((line, at) => at === index ? { ...line, [key]: value } : line));
  }

  async function submitCategory(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form);
    await perform(() => write(`${root}/categories`, { name: field(data, "name") }), "Category saved.", form);
  }

  async function submitProduct(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form);
    await perform(() => write(`${root}/products`, {
      sku: field(data, "sku"), name: field(data, "name"), aliases: productAliases(field(data, "aliases")), category_id: optional(field(data, "category_id")),
      unit: field(data, "unit"), purchase_price: field(data, "purchase_price"),
      selling_price: field(data, "selling_price"), minimum_stock: field(data, "minimum_stock"),
    }), "Product created.", form);
  }

  async function saveProduct(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!editingProduct) return;
    const form = event.currentTarget; const data = new FormData(form);
    await perform(() => write(`${root}/products/${editingProduct.id}`, {
      name: field(data, "name"), sku: field(data, "sku"), aliases: productAliases(field(data, "aliases")), category_id: optional(field(data, "category_id")),
      unit: field(data, "unit"), purchase_price: field(data, "purchase_price"),
      selling_price: field(data, "selling_price"), minimum_stock: field(data, "minimum_stock"),
      active: field(data, "active") === "true",
    }, "PATCH"), "Product updated.");
  }

  async function submitSupplier(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form);
    await perform(() => write(`${root}/suppliers`, { name: field(data, "name"), phone: optional(field(data, "phone")) }), "Supplier saved.", form);
  }

  async function submitQuote(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form);
    const supplierId = field(data, "supplier_id"); const productId = field(data, "product_id");
    await perform(() => write(`${root}/suppliers/${supplierId}/quotes/${productId}`, {
      product_id: productId, quoted_price: field(data, "quoted_price"),
      minimum_order_quantity: field(data, "minimum_order_quantity"),
      pack_size: field(data, "pack_size"), lead_time_days: Number(field(data, "lead_time_days")),
    }, "PUT"), "Supplier price saved.", form);
  }

  async function submitStock(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form);
    await perform(() => write(`${root}/inventory/batches`, {
      product_id: field(data, "product_id"), quantity: field(data, "quantity"),
      unit_cost: field(data, "unit_cost"), expiry_date: optional(field(data, "expiry_date")),
    }, "POST", true), "Stock received.", form);
  }

  async function submitAdjustment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form);
    await perform(() => write(`${root}/inventory/adjustments`, {
      batch_id: field(data, "batch_id"), quantity_change: field(data, "quantity_change"),
      reason: field(data, "reason"),
    }, "POST", true), "Stock adjustment recorded.", form);
  }

  async function submitSale(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form);
    const payments = (["cash", "upi", "credit"] as const).map(method => ({ method, amount: field(data, method) })).filter(payment => Number(payment.amount) > 0);
    await perform(async () => {
      await write(`${root}/sales`, {
        items: saleLines.map(line => ({ product_id: line.product_id, quantity: line.quantity, unit_price: optional(line.unit_price) })),
        discount_amount: field(data, "discount_amount"), payments,
        customer_id: optional(field(data, "customer_id")),
        due_at: field(data, "due_at") ? new Date(`${field(data, "due_at")}T23:59:59+05:30`).toISOString() : null,
      }, "POST", true);
      setSaleLines([emptyLine()]);
    }, "Sale recorded and stock updated.", form);
  }

  function importHistoricalCsv(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    Papa.parse<Record<string, string>>(file, {
      header: true, skipEmptyLines: true,
      complete: result => {
        if (result.errors.length) {
          setError(`CSV row ${(result.errors[0].row ?? 0) + 2}: ${result.errors[0].message}`);
          return;
        }
        const required = ["occurred_on", "sku", "quantity", "unit_price", "unit_cost", "payment_method"];
        if (required.some(column => !result.meta.fields?.includes(column))) {
          setError(`CSV needs these columns: ${required.join(", ")}.`);
          return;
        }
        if (result.data.length < 1 || result.data.length > 5000) {
          setError("Import between 1 and 5,000 sales rows per file.");
          return;
        }
        const rows = result.data.map(row => ({
          occurred_on: row.occurred_on, sku: row.sku, quantity: row.quantity,
          unit_price: row.unit_price, unit_cost: row.unit_cost,
          payment_method: row.payment_method?.toLowerCase(),
          customer_name: optional(row.customer_name?.trim() ?? ""),
          due_on: optional(row.due_on?.trim() ?? ""),
        }));
        void perform(async () => {
          const encoded = new TextEncoder().encode(JSON.stringify(rows));
          const digest = await crypto.subtle.digest("SHA-256", encoded);
          const hash = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
          await businessApi(`${root}/imports/sales`, {
            method: "POST",
            headers: { "Idempotency-Key": `historical-csv-${hash}` },
            body: JSON.stringify({ rows }),
          });
        }, language === "hi" ? `${rows.length} पुरानी बिक्री आयात हुईं। मौजूदा स्टॉक नहीं बदला।` : `${rows.length} historical sales imported. Current stock was not changed.`);
      },
      error: cause => setError(cause.message),
    });
    event.target.value = "";
  }

  async function submitCustomer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form);
    await perform(() => write(`${root}/customers`, { name: field(data, "name"), phone: optional(field(data, "phone")) }), "Customer saved.", form);
  }

  async function submitCredit(event: FormEvent<HTMLFormElement>, repayment: boolean) {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form);
    await perform(() => write(`${root}/credit/${repayment ? "repayments" : "transactions"}`, {
      customer_id: field(data, "customer_id"), amount: field(data, "amount"),
      ...(repayment ? { method: field(data, "method") } : { due_at: field(data, "due_at") ? new Date(`${field(data, "due_at")}T23:59:59+05:30`).toISOString() : null }),
    }, "POST", true), repayment ? "Repayment recorded." : "Credit added.", form);
  }

  async function submitExpense(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form);
    await perform(() => write(`${root}/expenses`, {
      category: field(data, "category"), amount: field(data, "amount"), note: optional(field(data, "note")),
    }, "POST", true), "Expense recorded.", form);
  }

  async function submitPurchase(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form);
    await perform(async () => {
      await write(`${root}/purchases`, {
        supplier_id: field(data, "supplier_id"),
        items: purchaseLines.map(line => ({
          product_id: line.product_id, quantity: line.quantity, unit_cost: line.unit_cost,
          expiry_date: optional(line.expiry_date),
        })),
      }, "POST", true);
      setPurchaseLines([emptyLine()]);
    }, "Purchase order created.", form);
  }

  async function submitSupplierPayment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form);
    await perform(() => write(`${root}/purchases/${field(data, "purchase_id")}/payments`, {
      amount: field(data, "amount"), method: field(data, "method"),
    }, "POST", true), "Supplier payment recorded.", form);
  }

  async function showStatement(customerId: string) {
    setError("");
    try { setStatement(await businessApi<Statement>(`${root}/credit/customers/${customerId}`)); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Could not load statement."); }
  }

  async function downloadInvoice(saleId: string) {
    setError("");
    try {
      const html = await businessHtml(`${root}/sales/${saleId}/invoice`);
      const url = URL.createObjectURL(new Blob([html], { type: "text/html" }));
      const link = document.createElement("a"); link.href = url; link.download = `dukaanmitra-invoice-${saleId}.html`;
      link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not download invoice."); }
  }

  if (loading) return <main className="mx-auto max-w-6xl space-y-5 px-4 py-8 md:px-6" aria-busy="true"><div className="h-8 w-48 animate-pulse rounded-lg bg-slate-200" /><div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{[1, 2, 3, 4, 5, 6].map(item => <div key={item} className="h-32 animate-pulse rounded-2xl bg-slate-200" />)}</div><p className="sr-only">{t("Loading business workspace…")}</p></main>;
  if (!shop) return <main className="mx-auto max-w-6xl px-6 py-12"><Link href="/shops">← {t("Switch shop")}</Link><p role="alert" className="mt-5 text-red-700">{error || (queryError instanceof Error ? queryError.message : "Shop could not be loaded.")}</p><button type="button" onClick={() => void refresh()} className={`mt-4 ${secondary}`}>{t("Retry")}</button></main>;

  return <main className={`mx-auto grid min-h-dvh max-w-[1600px] gap-0 lg:h-dvh lg:min-h-0 lg:grid-rows-[minmax(0,1fr)] lg:overflow-hidden ${sidebarCollapsed ? "lg:grid-cols-[78px_minmax(0,1fr)]" : "lg:grid-cols-[260px_minmax(0,1fr)]"}`}>
    <aside aria-label="Shop navigation" className="business-scroll hidden border-r border-[#e2e8e4] bg-white px-3 py-5 lg:block lg:h-full lg:min-h-0 lg:overflow-y-auto lg:overscroll-contain">
      <div className={`flex items-center gap-2 px-1 ${sidebarCollapsed ? "flex-col" : "justify-between"}`}><Link href="/shops" className="flex items-center gap-2 overflow-hidden font-extrabold tracking-tight text-[#065f46]" title="DukaanMitra"><span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-[#065f46] text-white"><Store size={19} /></span>{!sidebarCollapsed && <span>DukaanMitra</span>}</Link><button type="button" onClick={() => { setNavSearch(""); setSidebarCollapsed(value => !value); }} className="rounded-lg p-2 text-[#64748b] hover:bg-[#f0f7f1]" aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}>{sidebarCollapsed ? <ChevronRight size={17} /> : <ChevronLeft size={17} />}</button></div>
      <Link href="/shops" className={`mt-6 flex items-center gap-3 rounded-xl border border-[#e2e8e4] p-3 hover:bg-[#f8faf7] ${sidebarCollapsed ? "justify-center" : ""}`} title={shop.name}><span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-[#eaf7ef] font-bold text-[#065f46]">{shop.name.slice(0, 1).toUpperCase()}</span>{!sidebarCollapsed && <span className="min-w-0 flex-1"><strong className="block truncate text-xs">{shop.name}</strong><span className="block truncate text-[11px] text-[#64748b]">{shop.location || t("Switch shop")}</span></span>}{!sidebarCollapsed && <ChevronRight size={14} className="text-[#64748b]" />}</Link>
      {!sidebarCollapsed && <label className="mt-5 flex items-center gap-2 rounded-xl border border-[#e2e8e4] bg-[#f8faf7] px-3 text-[#64748b]"><Search size={16} /><input aria-label="Find navigation page" value={navSearch} onChange={event => setNavSearch(event.target.value)} placeholder="Find a page…" className="w-full bg-transparent py-2.5 text-xs outline-none" /></label>}
      <nav aria-label="Business sections" className="mt-5 space-y-5">
        {[
          { title: "Workspace", links: [{ id: "overview", label: "Overview", icon: LayoutDashboard, href: `${root}/operations` }, { id: "assistant", label: "Business assistant", icon: MessageCircle, href: `${root}/assistant` }] },
          { title: "Business management", links: tabs.filter(item => ["sales", "inventory", "credit", "expenses", "suppliers", "purchases", "products"].includes(item.id)).map(item => ({ ...item, href: `${root}/operations/${item.id}` })) },
          { title: "Business intelligence", links: [{ id: "reports", label: "Reports", icon: BarChart3, href: `${root}/operations/reports` }, { id: "forecasts", label: "Demand forecasts", icon: TrendingUp, href: `${root}/forecasts` }, { id: "planner", label: "Purchase planner", icon: Calculator, href: `${root}/planner` }] },
          { title: "Settings", links: [{ id: "notifications", label: "Notifications", icon: Bell, href: `${root}/notifications` }, { id: "shop", label: "Shop access", icon: Store, href: root }] },
        ].map(group => {
          const links = group.links.filter(item => !navSearch || item.label.toLowerCase().includes(navSearch.toLowerCase()));
          return links.length ? <div key={group.title}>{!sidebarCollapsed && <p className="px-3 text-[10px] font-extrabold uppercase tracking-[.13em] text-[#64748b]">{group.title}</p>}<div className="mt-2 space-y-0.5">{links.map(item => { const Icon = item.icon; return <Link key={item.id} href={item.href} title={t(item.label)} aria-current={tab === item.id ? "page" : undefined} className={`flex min-h-10 items-center gap-3 rounded-xl px-3 py-2 text-xs font-semibold transition-colors ${tab === item.id ? "bg-[#e9f7ef] text-[#065f46]" : "text-[#52615b] hover:bg-[#f3f8f4] hover:text-[#065f46]"} ${sidebarCollapsed ? "justify-center" : ""}`}><Icon size={17} className="shrink-0" aria-hidden="true" />{!sidebarCollapsed && <span>{t(item.label)}</span>}</Link>; })}</div></div> : null;
        })}
      </nav>
    </aside>
    <div aria-label="Business content" className="business-scroll min-w-0 lg:h-full lg:min-h-0 lg:overflow-y-auto lg:overscroll-contain">
    <div className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b border-[#e2e8e4] bg-white/95 px-4 py-3 backdrop-blur-sm md:px-7"><div className="flex min-w-0 items-center gap-2 text-xs text-[#64748b]"><Link href="/shops" className="hover:text-[#065f46]">Shops</Link><ChevronRight size={14} /><span className="truncate">{shop.name}</span><ChevronRight size={14} /><strong className="text-[#172b24]">{t(tabs.find(item => item.id === tab)?.label ?? "Overview")}</strong></div><div className="flex items-center gap-2"><button type="button" onClick={() => setQuickSearchOpen(true)} aria-label="Search pages" className="rounded-lg border border-[#e2e8e4] p-2 text-[#52615b] hover:bg-[#f8faf7]"><Search size={17} /></button><label htmlFor="business-language" className="sr-only">{t("Language")}</label><select id="business-language" value={language} onChange={event => { const next = event.target.value as BusinessLanguage; setSelectedLanguage(next); window.localStorage.setItem(`dukaan-language-${shopId}`, next); document.documentElement.lang = next; }} className="rounded-lg border border-[#e2e8e4] bg-white px-2 py-2 text-xs font-semibold"><option value="en">English</option><option value="hi">हिन्दी</option></select><Link href={`${root}/notifications`} aria-label="Notifications" className="rounded-lg border border-[#e2e8e4] p-2 text-[#52615b] hover:bg-[#f8faf7]"><Bell size={17} /></Link><Link href={root} aria-label="Shop profile and access" className="flex size-9 items-center justify-center rounded-full bg-[#eaf7ef] text-xs font-extrabold text-[#065f46]">{shop.name.slice(0, 1).toUpperCase()}</Link></div></div>
    <div className="mx-auto max-w-[1320px] px-4 py-6 md:px-7 md:py-8">
    <div className="flex flex-wrap items-center justify-between gap-3"><div><p className="dm-eyebrow">{t("Business workspace")}</p><h1 className="mt-1 text-2xl font-extrabold tracking-tight sm:text-3xl">{t(tabs.find(item => item.id === tab)?.label ?? "Overview")}</h1></div>{tab !== "overview" && tab !== "reports" && <div className="flex flex-wrap gap-2"><label className="flex min-h-11 items-center gap-2 rounded-xl border border-[#e2e8e4] bg-white px-3 text-[#64748b]"><Search size={17} /><input aria-label="Search loaded records on this page" value={listSearch} onChange={event => setListSearch(event.target.value)} placeholder="Search loaded records…" className="w-48 bg-transparent text-sm text-[#172b24] outline-none" /></label><select aria-label="Sort loaded records" value={listSort} onChange={event => setListSort(event.target.value as "default" | "asc" | "desc")} className="rounded-xl border border-[#e2e8e4] bg-white px-3 text-xs font-bold text-[#065f46]"><option value="default">Default order</option><option value="asc">{["sales", "expenses", "purchases"].includes(tab) ? "Oldest first" : "Name A–Z"}</option><option value="desc">{["sales", "expenses", "purchases"].includes(tab) ? "Newest first" : "Name Z–A"}</option></select></div>}</div>
    {shop.is_demo && <p className="mt-3 inline-block rounded-lg bg-amber-100 px-3 py-2 text-xs font-semibold text-amber-900">{t("Synthetic demo data")}</p>}
    <details className="sticky top-2 z-30 mt-5 rounded-2xl border border-teal-200 bg-white shadow-sm lg:hidden">
      <summary className="flex cursor-pointer list-none items-center gap-2 rounded-2xl px-4 py-3 font-semibold text-teal-900 [&::-webkit-details-marker]:hidden"><Menu size={19} aria-hidden="true" />{language === "hi" ? "मेन्यू" : "Menu"}<span className="ml-auto text-sm font-normal text-slate-600">{t(tabs.find(item => item.id === tab)?.label ?? "Overview")}</span></summary>
      <nav aria-label="Business sections" className="business-scroll grid max-h-[60dvh] gap-1 overflow-y-auto border-t border-teal-100 p-2 overscroll-contain">
        <Link href="/shops" className="rounded-xl px-3 py-2 text-sm font-semibold text-teal-800 hover:bg-teal-50">← {t("Switch shop")}</Link>
        <Link href={`${root}/assistant`} className="rounded-xl bg-amber-50 px-3 py-2 text-sm font-semibold text-amber-950 hover:bg-amber-100">{language === "hi" ? "व्यापार सहायक" : "Business assistant"}</Link>
        <Link href={`${root}/forecasts`} className="rounded-xl bg-teal-50 px-3 py-2 text-sm font-semibold text-teal-950 hover:bg-teal-100">{language === "hi" ? "मांग का पूर्वानुमान" : "Demand forecasts"}</Link>
        <Link href={`${root}/planner`} className="rounded-xl bg-teal-50 px-3 py-2 text-sm font-semibold text-teal-950 hover:bg-teal-100">{language === "hi" ? "स्मार्ट खरीद योजना" : "Smart Purchase Planner"}</Link>
        <Link href={`${root}/notifications`} className="rounded-xl bg-teal-50 px-3 py-2 text-sm font-semibold text-teal-950 hover:bg-teal-100">{language === "hi" ? "सूचनाएँ" : "Notifications"}</Link>
        {tabs.map(item => <Link key={item.id} href={item.id === "overview" ? `${root}/operations` : `${root}/operations/${item.id}`} aria-current={tab === item.id ? "page" : undefined} className={`rounded-xl px-3 py-2 text-sm font-semibold ${tab === item.id ? "bg-teal-800 text-white" : "text-slate-700 hover:bg-teal-50"}`}>{t(item.label)}</Link>)}
        <Link href={root} className="rounded-xl border-t border-slate-200 px-3 py-2 text-sm font-semibold text-teal-800">{t(shop.role === "owner" ? "Shop access" : "Shop details")} →</Link>
      </nav>
    </details>
    {(error || queryError) && <div role="alert" className="mt-5 rounded-xl bg-red-50 p-4 text-red-800"><p>{error || (queryError instanceof Error ? queryError.message : "Could not load shop data.")}</p>{queryError && <button type="button" onClick={() => void refresh()} className="mt-2 font-semibold underline">{t("Retry")}</button>}</div>}
    {notice && <p role="status" className="fixed bottom-4 left-4 z-50 max-w-[min(420px,calc(100vw-2rem))] rounded-xl border border-[#b9d5c7] bg-white p-4 text-sm font-semibold text-[#065f46] shadow-xl">{notice}</p>}
    {(productsQuery.hasNextPage && needsProducts || suppliersQuery.hasNextPage && needsSuppliers || customersQuery.hasNextPage && needsCustomers || batchesQuery.hasNextPage && tab === "inventory") && <div className="mt-4 flex flex-wrap gap-2" aria-label="Load more choices">
      {productsQuery.hasNextPage && needsProducts && <MoreButton label={language === "hi" ? "और उत्पाद दिखाएँ" : "Load more products"} loading={productsQuery.isFetchingNextPage} onClick={() => void productsQuery.fetchNextPage()} />}
      {suppliersQuery.hasNextPage && needsSuppliers && <MoreButton label={language === "hi" ? "और आपूर्तिकर्ता दिखाएँ" : "Load more suppliers"} loading={suppliersQuery.isFetchingNextPage} onClick={() => void suppliersQuery.fetchNextPage()} />}
      {customersQuery.hasNextPage && needsCustomers && <MoreButton label={language === "hi" ? "और ग्राहक दिखाएँ" : "Load more customers"} loading={customersQuery.isFetchingNextPage} onClick={() => void customersQuery.fetchNextPage()} />}
      {batchesQuery.hasNextPage && tab === "inventory" && <MoreButton label={language === "hi" ? "और बैच दिखाएँ" : "Load more batches"} loading={batchesQuery.isFetchingNextPage} onClick={() => void batchesQuery.fetchNextPage()} />}
    </div>}
    {(tab === "overview" || tab === "reports") && <details className="mt-5" open={tab === "reports" ? true : undefined}><summary className="inline-flex min-h-10 items-center rounded-xl border border-[#e2e8e4] bg-white px-4 text-xs font-bold text-[#065f46] hover:bg-[#f0faf5]">{t("Date range")} · {summary ? `${summary.start_date} – ${summary.end_date}` : ""}</summary><div className="mt-3"><Section title={t("Date range")}><form onSubmit={event => { event.preventDefault(); if (reportStart && reportEnd && reportStart > reportEnd) { setError("From date must be before To date."); return; } setError(""); setAppliedStart(reportStart); setAppliedEnd(reportEnd); setAppliedCategory(reportCategory); }} className="flex flex-wrap items-end gap-3"><label className="text-sm">{t("From")}<input type="date" value={reportStart} onChange={event => setReportStart(event.target.value)} className={`mt-1 ${input}`} /></label><label className="text-sm">{t("To")}<input type="date" value={reportEnd} onChange={event => setReportEnd(event.target.value)} className={`mt-1 ${input}`} /></label><label className="min-w-40 text-sm">{t("Category")}<select value={reportCategory} onChange={event => setReportCategory(event.target.value)} className={`mt-1 ${input}`}><option value="">{t("All categories")}</option>{categories.map(category => <option key={category.id} value={category.id}>{category.name}</option>)}</select></label><button className={button}>{t("Apply filters")}</button><button type="button" className={secondary} onClick={() => { setReportStart(""); setReportEnd(""); setReportCategory(""); setAppliedStart(""); setAppliedEnd(""); setAppliedCategory(""); }}>{t("Clear filters")}</button></form></Section></div></details>}
    <div className="mt-6 space-y-6">
      {tab === "overview" && summary && todaySummary && month && alertsQuery.data && <BusinessDashboard shopId={shopId} today={todaySummary} month={month} range={summary} alerts={alertsQuery.data} language={language} />}
      {tab === "products" && <><Section title={t("Add category")}><form onSubmit={submitCategory} className="flex flex-wrap gap-3"><label className="min-w-52 flex-1 text-sm">{t("Category name")}<input required name="name" className={`mt-1 ${input}`} /></label><button disabled={busy} className={button}>{t("Add category")}</button></form><p className="mt-3 text-sm text-slate-600">{categories.map(category => category.name).join(" · ") || "No categories yet"}</p></Section>
        <Section title={t("Add product")}><form onSubmit={submitProduct} className="grid gap-3 md:grid-cols-3"><label className="text-sm">{t("SKU")}<input required name="sku" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Name")}<input required name="name" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Product aliases")}<input name="aliases" placeholder="Chawal, चावल" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Category")}<select name="category_id" className={`mt-1 ${input}`}><option value="">{t("No category")}</option>{categories.map(category => <option key={category.id} value={category.id}>{category.name}</option>)}</select></label><label className="text-sm">{t("Unit")}<input required name="unit" defaultValue="piece" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Purchase price")} ₹<input required name="purchase_price" type="number" min="0" step="0.01" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Selling price")} ₹<input required name="selling_price" type="number" min="0" step="0.01" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Minimum stock")}<input required name="minimum_stock" type="number" min="0" step="0.001" defaultValue="0" className={`mt-1 ${input}`} /></label><button disabled={busy} className={button}>{t("Create product")}</button></form></Section>
        <Section title={t("Product catalog")}><div className="overflow-x-auto"><table className="dm-table min-w-[650px]"><thead><tr><th className="p-2">{t("Product")}</th><th className="p-2">{t("SKU")}</th><th className="p-2">{t("Stock")}</th><th className="p-2">{t("Prices")}</th><th className="p-2">{t("Status")}</th><th className="p-2"></th></tr></thead><tbody>{orderRows(products.filter(product => matches(product.name, product.sku)), product => product.name).map(product => <tr key={product.id} className="border-t"><td className="p-2 font-medium">{product.name}</td><td className="p-2">{product.sku}</td><td className="p-2">{product.quantity} {product.unit}</td><td className="p-2">₹{product.purchase_price} / ₹{product.selling_price}</td><td className="p-2">{product.active === false ? "Inactive" : "Active"}</td><td className="p-2"><button type="button" onClick={() => setEditingProduct(product)} className="text-teal-800 underline">{t("Edit")}</button></td></tr>)}</tbody></table></div>{products.length === 0 && <p className="text-slate-500">{t("No products yet.")}</p>}{editingProduct && <form key={editingProduct.id} onSubmit={saveProduct} className="mt-5 grid gap-3 rounded-xl bg-slate-50 p-4 md:grid-cols-3"><h3 className="md:col-span-3 font-semibold">Edit {editingProduct.name}</h3><label className="text-sm">{t("Name")}<input required name="name" defaultValue={editingProduct.name} className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Product aliases")}<input name="aliases" defaultValue={editingProduct.aliases?.join(", ") ?? ""} className={`mt-1 ${input}`} /></label><label className="text-sm">{t("SKU")}<input required name="sku" defaultValue={editingProduct.sku} className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Category")}<select name="category_id" defaultValue={editingProduct.category_id ?? ""} className={`mt-1 ${input}`}><option value="">{t("No category")}</option>{categories.map(category => <option key={category.id} value={category.id}>{category.name}</option>)}</select></label><label className="text-sm">{t("Unit")}<input required name="unit" defaultValue={editingProduct.unit} className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Purchase price")} ₹<input required name="purchase_price" type="number" min="0" step="0.01" defaultValue={editingProduct.purchase_price} className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Selling price")} ₹<input required name="selling_price" type="number" min="0" step="0.01" defaultValue={editingProduct.selling_price} className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Minimum stock")}<input required name="minimum_stock" type="number" min="0" step="0.001" defaultValue={editingProduct.minimum_stock ?? "0"} className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Status")}<select name="active" defaultValue={String(editingProduct.active !== false)} className={`mt-1 ${input}`}><option value="true">{t("Active")}</option><option value="false">{t("Inactive")}</option></select></label><div className="flex gap-2"><button disabled={busy} className={button}>{t("Save")}</button><button type="button" onClick={() => setEditingProduct(null)} className={secondary}>{t("Cancel")}</button></div></form>}</Section></>}

      {tab === "suppliers" && <><Section title={t("Add supplier")}><form onSubmit={submitSupplier} className="grid gap-3 md:grid-cols-3"><label className="text-sm">{t("Name")}<input required name="name" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Phone (optional)")}<input name="phone" className={`mt-1 ${input}`} /></label><button disabled={busy} className={button}>{t("Add supplier")}</button></form></Section><Section title={t("Record supplier price")}><form onSubmit={submitQuote} className="grid gap-3 md:grid-cols-3"><label className="text-sm">{t("Supplier")}<select required name="supplier_id" className={`mt-1 ${input}`}><option value="">{t("Choose supplier")}</option>{suppliers.map(supplier => <option key={supplier.id} value={supplier.id}>{supplier.name}</option>)}</select></label><label className="text-sm">{t("Product")}<select required name="product_id" className={`mt-1 ${input}`}><option value="">{t("Choose product")}</option>{products.map(product => <option key={product.id} value={product.id}>{product.name}</option>)}</select></label><label className="text-sm">{t("Quoted price")} ₹<input required name="quoted_price" type="number" min="0" step="0.01" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Minimum order")}<input required name="minimum_order_quantity" type="number" min="0.001" step="0.001" defaultValue="1" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Pack size")}<input required name="pack_size" type="number" min="0.001" step="0.001" defaultValue="1" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Lead time (days)")}<input required name="lead_time_days" type="number" min="0" max="365" defaultValue="0" className={`mt-1 ${input}`} /></label><button disabled={busy} className={button}>{t("Save price")}</button></form></Section><Section title={t("Suppliers")}><ul className="space-y-2">{orderRows(suppliers.filter(supplier => matches(supplier.name, supplier.phone)), supplier => supplier.name).map(supplier => <li key={supplier.id} className="rounded-lg border p-3">{supplier.name}{supplier.phone && <span className="ml-3 text-slate-500">{supplier.phone}</span>}</li>)}</ul>{suppliers.length === 0 && <p className="text-slate-500">{t("No suppliers yet.")}</p>}</Section></>}

      {tab === "suppliers" && <Section title={t("Compare supplier prices")}><label className="block max-w-sm text-sm">{t("Product")}<select value={priceProduct} onChange={event => setPriceProduct(event.target.value)} className={`mt-1 ${input}`}><option value="">{t("Choose product")}</option>{products.map(product => <option key={product.id} value={product.id}>{product.name}</option>)}</select></label>{quotesQuery.isPending && priceProduct && <p className="mt-3 text-sm text-slate-500">{t("Loading prices…")}</p>}{quotesQuery.data && <div className="mt-4 space-y-2">{quotesQuery.data.length ? quotesQuery.data.map(quote => <div key={quote.supplier_id} className="flex flex-wrap justify-between gap-2 rounded-xl border p-3 text-sm"><strong>{quote.supplier_name}</strong><span>₹{quote.quoted_price} · {t("Minimum order")} {quote.minimum_order_quantity} · {quote.lead_time_days} {t("days")}</span></div>) : <p className="text-slate-500">{t("No supplier prices recorded for this product.")}</p>}</div>}</Section>}
      {tab === "inventory" && <><Section title={t("Receive stock")}><form onSubmit={submitStock} className="grid gap-3 md:grid-cols-3"><label className="text-sm">{t("Product")}<select required name="product_id" className={`mt-1 ${input}`}><option value="">{t("Choose product")}</option>{products.filter(product => product.active !== false).map(product => <option key={product.id} value={product.id}>{product.name}</option>)}</select></label><label className="text-sm">{t("Quantity")}<input required name="quantity" type="number" min="0.001" step="0.001" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Unit cost")} ₹<input required name="unit_cost" type="number" min="0" step="0.01" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Expiry date (optional)")}<input name="expiry_date" type="date" className={`mt-1 ${input}`} /></label><button disabled={busy} className={button}>{t("Receive stock")}</button></form></Section><Section title={t("Adjust a batch")}><form onSubmit={submitAdjustment} className="grid gap-3 md:grid-cols-3"><label className="text-sm">{t("Batch")}<select required name="batch_id" className={`mt-1 ${input}`}><option value="">{t("Choose batch")}</option>{batches.map(batch => <option key={batch.id} value={batch.id}>{products.find(product => product.id === batch.product_id)?.name ?? "Product"} · {batch.remaining_quantity} left · {batch.expiry_date ?? "no expiry"}</option>)}</select></label><label className="text-sm">{t("Quantity change (+ or −)")}<input required name="quantity_change" type="number" step="0.001" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Reason")}<select name="reason" className={`mt-1 ${input}`}><option value="count_correction">{t("Count correction")}</option><option value="damage">{t("Damage")}</option><option value="wastage">{t("Wastage")}</option><option value="return">{t("Return")}</option></select></label><button disabled={busy} className={button}>{t("Record adjustment")}</button></form></Section><Section title={t("Current stock")}><div className="overflow-x-auto"><table className="dm-table min-w-[650px]"><thead><tr><th className="p-2">{t("Product")}</th><th className="p-2">{t("Available")}</th><th className="p-2">{t("Minimum")}</th><th className="p-2">{t("Average unit cost")}</th><th className="p-2">{t("Total cost")}</th></tr></thead><tbody>{orderRows(stock.filter(row => matches(row.name, row.sku)), row => row.name).map(row => <tr key={row.product_id} className={`border-t ${row.low_stock ? "bg-amber-50" : ""}`}><td className="p-2">{row.name}</td><td className="p-2">{row.quantity} {row.unit}</td><td className="p-2">{row.minimum_stock}</td><td className="p-2">{stockCost(row.average_unit_cost, row.unit)}</td><td className="p-2">{stockCost(row.inventory_value)}</td></tr>)}</tbody></table></div></Section></>}

      {tab === "inventory" && alertsQuery.data && <Section title={t("Stock alerts")}><div className="grid gap-4 sm:grid-cols-3"><div><h3 className="font-semibold">{t("Low-stock products")} ({alertsQuery.data.low_stock.length})</h3>{alertsQuery.data.low_stock.map(row => <p key={row.product_id} className="mt-2 text-sm">{row.name}: {row.quantity} {row.unit}</p>)}</div><div><h3 className="font-semibold">{t("Expiring soon")} ({alertsQuery.data.expiring.length})</h3>{alertsQuery.data.expiring.map(row => <p key={row.id} className="mt-2 text-sm">{row.product_name}: {row.expiry_date}</p>)}</div><div><h3 className="font-semibold">{t("Slow-moving products")} ({alertsQuery.data.slow_moving.length})</h3>{alertsQuery.data.slow_moving.map(row => <p key={row.product_id} className="mt-2 text-sm">{row.name}: {row.quantity} {row.unit}</p>)}</div></div></Section>}
      {tab === "sales" && <><Section title={t("Import historical sales CSV")}><p className="mb-3 text-sm text-slate-600">{t("Columns: occurred_on (YYYY-MM-DD), sku, quantity, unit_price, unit_cost, payment_method (cash, upi or credit). Optional: customer_name and due_on. Each row creates one past sale. Imports do not change current stock; include actual historical unit cost for reliable profit.")}</p><label className="inline-block cursor-pointer rounded-xl border border-teal-300 px-4 py-2 font-semibold text-teal-900">{t("Choose CSV")}<input type="file" accept=".csv,text/csv" onChange={importHistoricalCsv} disabled={busy} className="sr-only" /></label></Section><Section title={t("Record sale")}><form onSubmit={submitSale} className="space-y-4"><div className="space-y-3">{saleLines.map((line, index) => <div key={index} className="grid gap-2 rounded-xl bg-slate-50 p-3 md:grid-cols-4"><label className="text-sm">{t("Product")}<select required value={line.product_id} onChange={event => updateLine(setSaleLines, index, "product_id", event.target.value)} className={`mt-1 ${input}`}><option value="">{t("Choose product")}</option>{products.filter(product => product.active !== false).map(product => <option key={product.id} value={product.id}>{product.name} · ₹{product.selling_price}</option>)}</select></label><label className="text-sm">{t("Quantity")}<input required type="number" min="0.001" step="0.001" value={line.quantity} onChange={event => updateLine(setSaleLines, index, "quantity", event.target.value)} className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Override unit price ₹ (optional)")}<input type="number" min="0" step="0.01" value={line.unit_price} onChange={event => updateLine(setSaleLines, index, "unit_price", event.target.value)} className={`mt-1 ${input}`} /></label><button type="button" onClick={() => setSaleLines(current => current.filter((_, at) => at !== index))} disabled={saleLines.length === 1} className="self-end text-sm text-red-700 disabled:opacity-40">{t("Remove line")}</button></div>)}</div><button type="button" onClick={() => setSaleLines(current => [...current, emptyLine()])} className={secondary}>{t("Add another product")}</button><div className="grid gap-3 md:grid-cols-3"><label className="text-sm">{t("Discount")} ₹<input name="discount_amount" type="number" min="0" step="0.01" defaultValue="0" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Customer for credit")}<select name="customer_id" className={`mt-1 ${input}`}><option value="">{t("No customer")}</option>{customers.map(customer => <option key={customer.id} value={customer.id}>{customer.name}</option>)}</select></label><label className="text-sm">{t("Credit due date (optional)")}<input name="due_at" type="date" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Cash")} ₹<input name="cash" type="number" min="0" step="0.01" defaultValue="0" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("UPI ₹")}<input name="upi" type="number" min="0" step="0.01" defaultValue="0" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Credit")} ₹<input name="credit" type="number" min="0" step="0.01" defaultValue="0" className={`mt-1 ${input}`} /></label></div><p className="text-sm text-slate-600">{t("Enter payment amounts that add up to the sale total after discount. Stock and customer credit update together.")}</p><button disabled={busy} className={button}>{t("Record sale")}</button></form></Section><Section title={t("Recent sales")}><div className="space-y-2">{orderRows(sales.filter(sale => matches(sale.total_amount, sale.status, sale.source)), sale => sale.occurred_at).map(sale => <div key={sale.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3 text-sm"><div><strong>₹{sale.total_amount}</strong> · {dateLabel(sale.occurred_at)} · {sale.status}{sale.source === "import" && " · Imported"}</div><div className="flex gap-3"><button type="button" onClick={() => void downloadInvoice(sale.id)} className="text-teal-800 underline">{t("Invoice")}</button>{sale.status === "completed" && <button type="button" disabled={busy} onClick={() => void confirmPerform(() => write(`${root}/sales/${sale.id}/reverse`, undefined, "POST", true), sale.source === "import" ? "Imported sale reversed." : "Sale reversed and stock restored.")} className="text-red-700 underline">{t("Reverse")}</button>}</div></div>)}</div>{sales.length === 0 && <p className="text-slate-500">{t("No sales yet.")}</p>}</Section></>}

      {tab === "credit" && <><Section title={t("Add customer")}><form onSubmit={submitCustomer} className="grid gap-3 md:grid-cols-3"><label className="text-sm">{t("Name")}<input required name="name" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Phone (optional)")}<input name="phone" className={`mt-1 ${input}`} /></label><button disabled={busy} className={button}>{t("Add customer")}</button></form></Section><div className="grid gap-6 md:grid-cols-2"><Section title={t("Add credit")}><form onSubmit={event => void submitCredit(event, false)} className="space-y-3"><label className="block text-sm">{t("Customer")}<select required name="customer_id" className={`mt-1 ${input}`}><option value="">{t("Choose customer")}</option>{customers.map(customer => <option key={customer.id} value={customer.id}>{customer.name}</option>)}</select></label><label className="block text-sm">{t("Amount")} ₹<input required name="amount" type="number" min="0.01" step="0.01" className={`mt-1 ${input}`} /></label><label className="block text-sm">{t("Due date (optional)")}<input name="due_at" type="date" className={`mt-1 ${input}`} /></label><button disabled={busy} className={button}>{t("Add credit")}</button></form></Section><Section title={t("Record repayment")}><form onSubmit={event => void submitCredit(event, true)} className="space-y-3"><label className="block text-sm">{t("Customer")}<select required name="customer_id" className={`mt-1 ${input}`}><option value="">{t("Choose customer")}</option>{customers.map(customer => <option key={customer.id} value={customer.id}>{customer.name}</option>)}</select></label><label className="block text-sm">{t("Amount")} ₹<input required name="amount" type="number" min="0.01" step="0.01" className={`mt-1 ${input}`} /></label><label className="block text-sm">{t("Method")}<select name="method" className={`mt-1 ${input}`}><option value="cash">{t("Cash")}</option><option value="upi">UPI</option></select></label><button disabled={busy} className={button}>{t("Record repayment")}</button></form></Section></div><Section title={t("Customer balances")}><div className="space-y-2">{orderRows(balances.filter(balance => matches(balance.customer_name, balance.outstanding)), balance => balance.customer_name).map(balance => <div key={balance.customer_id} className="flex justify-between rounded-lg border p-3 text-sm"><button type="button" onClick={() => void showStatement(balance.customer_id)} className="font-medium text-teal-800 underline">{balance.customer_name}</button><span>₹{balance.outstanding}</span></div>)}</div>{statement && <div className="mt-5 rounded-xl bg-slate-50 p-4"><h3 className="font-semibold">{statement.customer_name} · Outstanding ₹{statement.outstanding}</h3><ul className="mt-3 space-y-1 text-sm">{statement.transactions.map(row => <li key={row.id}>{dateLabel(row.occurred_at)} · {row.kind} · ₹{row.amount_change}</li>)}</ul></div>}</Section></>}

      {tab === "credit" && overdueQuery.data && <Section title={t("Overdue credit")}><div className="space-y-2">{overdueQuery.data.length ? overdueQuery.data.map(row => <div key={row.customer_id} className="flex flex-wrap justify-between gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm"><span>{customers.find(customer => customer.id === row.customer_id)?.name ?? t("Customer")}</span><strong>₹{row.overdue_amount} · {dateLabel(row.oldest_due_at)}</strong></div>) : <p className="text-sm text-slate-500">{t("No overdue credit.")}</p>}</div></Section>}
      {tab === "expenses" && <><Section title={t("Record expense")}><form onSubmit={submitExpense} className="grid gap-3 md:grid-cols-4"><label className="text-sm">{t("Category")}<select name="category" className={`mt-1 ${input}`}><option value="rent">{t("Rent")}</option><option value="electricity">{t("Electricity")}</option><option value="transportation">{t("Transportation")}</option><option value="salary">{t("Salary")}</option><option value="miscellaneous">{t("Miscellaneous")}</option></select></label><label className="text-sm">{t("Amount")} ₹<input required name="amount" type="number" min="0.01" step="0.01" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Note")}<input name="note" className={`mt-1 ${input}`} /></label><button disabled={busy} className={button}>{t("Record expense")}</button></form></Section><Section title={t("Recent expenses")}><div className="space-y-2">{orderRows(expenses.filter(expense => matches(expense.category, expense.amount, expense.note)), expense => expense.occurred_at).map(expense => <div key={expense.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3 text-sm"><span>{expense.category} · ₹{expense.amount} · {dateLabel(expense.occurred_at)} {expense.reversed_at && "· Reversed"}</span>{!expense.reversed_at && <button type="button" disabled={busy} onClick={() => void confirmPerform(() => write(`${root}/expenses/${expense.id}/reverse`, undefined, "POST", true), "Expense reversed.")} className="text-red-700 underline">{t("Reverse")}</button>}</div>)}</div></Section></>}

      {tab === "purchases" && <><Section title={t("Create purchase order")}><form onSubmit={submitPurchase} className="space-y-4"><label className="block max-w-md text-sm">{t("Supplier")}<select required name="supplier_id" className={`mt-1 ${input}`}><option value="">{t("Choose supplier")}</option>{suppliers.map(supplier => <option key={supplier.id} value={supplier.id}>{supplier.name}</option>)}</select></label>{purchaseLines.map((line, index) => <div key={index} className="grid gap-2 rounded-xl bg-slate-50 p-3 md:grid-cols-4"><label className="text-sm">{t("Product")}<select required value={line.product_id} onChange={event => updateLine(setPurchaseLines, index, "product_id", event.target.value)} className={`mt-1 ${input}`}><option value="">{t("Choose product")}</option>{products.filter(product => product.active !== false).map(product => <option key={product.id} value={product.id}>{product.name}</option>)}</select></label><label className="text-sm">{t("Quantity")}<input required type="number" min="0.001" step="0.001" value={line.quantity} onChange={event => updateLine(setPurchaseLines, index, "quantity", event.target.value)} className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Unit cost")} ₹<input required type="number" min="0" step="0.01" value={line.unit_cost} onChange={event => updateLine(setPurchaseLines, index, "unit_cost", event.target.value)} className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Expiry (optional)")}<input type="date" value={line.expiry_date} onChange={event => updateLine(setPurchaseLines, index, "expiry_date", event.target.value)} className={`mt-1 ${input}`} /></label><button type="button" disabled={purchaseLines.length === 1} onClick={() => setPurchaseLines(current => current.filter((_, at) => at !== index))} className="text-sm text-red-700 disabled:opacity-40">{t("Remove line")}</button></div>)}<div className="flex gap-3"><button type="button" onClick={() => setPurchaseLines(current => [...current, emptyLine()])} className={secondary}>{t("Add product")}</button><button disabled={busy} className={button}>{t("Create order")}</button></div></form></Section><Section title={t("Pay supplier")}><form onSubmit={submitSupplierPayment} className="grid gap-3 md:grid-cols-4"><label className="text-sm">{t("Purchase order")}<select required name="purchase_id" className={`mt-1 ${input}`}><option value="">{t("Choose order")}</option>{purchases.filter(purchase => purchase.status !== "cancelled").map(purchase => <option key={purchase.id} value={purchase.id}>{suppliers.find(supplier => supplier.id === purchase.supplier_id)?.name ?? "Supplier"} · ₹{purchase.total_amount} · {purchase.status}</option>)}</select></label><label className="text-sm">{t("Amount")} ₹<input required name="amount" type="number" min="0.01" step="0.01" className={`mt-1 ${input}`} /></label><label className="text-sm">{t("Method")}<select name="method" className={`mt-1 ${input}`}><option value="cash">{t("Cash")}</option><option value="upi">UPI</option></select></label><button disabled={busy} className={button}>{t("Record payment")}</button></form></Section><Section title={t("Purchase orders")}><div className="space-y-2">{orderRows(purchases.filter(purchase => matches(purchase.status, purchase.total_amount, suppliers.find(supplier => supplier.id === purchase.supplier_id)?.name)), purchase => purchase.created_at).map(purchase => <div key={purchase.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3 text-sm"><span>{suppliers.find(supplier => supplier.id === purchase.supplier_id)?.name ?? "Supplier"} · ₹{purchase.total_amount} · {purchase.status} · {dateLabel(purchase.created_at)}</span>{purchase.status === "ordered" && <div className="flex gap-3"><button type="button" disabled={busy} onClick={() => void confirmPerform(() => write(`${root}/purchases/${purchase.id}/receive`, undefined, "POST", true), "Purchase received into stock.")} className="text-teal-800 underline">{t("Receive")}</button><button type="button" disabled={busy} onClick={() => void confirmPerform(() => write(`${root}/purchases/${purchase.id}/cancel`, undefined, "POST", true), "Purchase cancelled.")} className="text-red-700 underline">{t("Cancel")}</button></div>}</div>)}</div></Section></>}

      {tab === "reports" && summary && <>
        <section className="dm-card p-5"><div className="flex flex-wrap items-center justify-between gap-2"><div><p className="dm-eyebrow">Period comparison</p><h2 className="mt-1 text-lg font-bold">{language === "hi" ? "पिछली अवधि से तुलना" : "Compared with the previous period"}</h2></div><p className="text-xs text-[#64748b]">{previousStart} – {previousEnd}</p></div>{previousSummaryQuery.isLoading ? <div className="dm-skeleton mt-4 h-20" aria-label="Loading previous period" /> : previousSummaryQuery.data ? <div className="mt-4 grid gap-3 sm:grid-cols-3">{([["Revenue", summary.revenue, previousSummaryQuery.data.revenue], ["Gross profit", summary.gross_profit, previousSummaryQuery.data.gross_profit], ["Expenses", summary.operating_expenses, previousSummaryQuery.data.operating_expenses]] as const).map(([label, current, prior]) => { const difference = Number(current) - Number(prior); const percent = Number(prior) ? Math.abs(difference / Number(prior) * 100) : null; return <div key={label} className="rounded-xl bg-[#f8faf7] p-4"><p className="text-xs font-semibold text-[#64748b]">{t(label)}</p><p className="mt-2 text-xl font-extrabold tabular-nums">₹{Number(current).toLocaleString("en-IN", { maximumFractionDigits: 2 })}</p><p className={`mt-1 text-xs font-bold ${difference >= 0 ? "text-[#065f46]" : "text-[#dc2626]"}`}>{percent === null ? "No prior amount" : `${difference >= 0 ? "↑" : "↓"} ${percent.toFixed(1)}% vs previous`}</p></div>; })}</div> : <p className="mt-4 text-sm text-[#64748b]">Previous-period data is unavailable.</p>}</section>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {([
            ["Revenue", summary.revenue], ["Cost of goods sold", summary.cost_of_goods_sold],
            ["Gross profit", summary.gross_profit], ["Net operating profit", summary.net_operating_profit],
            ["Cash collected", summary.cash_collected], ["Customer repayments", summary.customer_repayments],
            ["Customer credit", summary.customer_credit_outstanding], ["Inventory value", summary.inventory_value],
            ["Expenses", summary.operating_expenses], ["Purchase payments", summary.purchase_payments],
            ["Net cash flow", summary.net_cash_flow],
          ] as const).map(([label, value]) => <div key={label} className="dm-card p-5"><p className="text-sm text-slate-600">{t(label)}</p><p className="mt-2 text-2xl font-bold">{value === null ? "—" : `₹${Number(value).toLocaleString("en-IN")}`}</p></div>)}
        </div>
        {appliedCategory && <p className="rounded-xl bg-amber-50 p-3 text-sm text-amber-900">{t("Product revenue and gross profit use the selected category. Cash, expenses, credit and stock remain shop-wide; net operating profit is unavailable for a category.")}</p>}
        <SalesChart summary={summary} language={language} />
        <div className="grid gap-6 xl:grid-cols-2">
          <Section title={t("Top-selling products")}>{summary.top_selling_products.length ? summary.top_selling_products.map(row => <p key={row.product_id} className="flex justify-between gap-3 border-b py-2 text-sm"><span>{row.name} · {row.quantity}</span><span>₹{row.revenue}</span></p>) : <p className="text-sm text-slate-500">{t("No products in this period.")}</p>}</Section>
          <Section title={t("Most profitable products")}>{summary.most_profitable_products.length ? summary.most_profitable_products.map(row => <p key={row.product_id} className="flex justify-between gap-3 border-b py-2 text-sm"><span>{row.name}</span><span>₹{row.gross_profit}</span></p>) : <p className="text-sm text-slate-500">{t("No products in this period.")}</p>}</Section>
          <Section title={t("Expense breakdown")}>{summary.expense_breakdown.length ? summary.expense_breakdown.map(row => <p key={row.category} className="flex justify-between gap-3 border-b py-2 text-sm"><span>{row.category}</span><span>₹{row.amount}</span></p>) : <p className="text-sm text-slate-500">{t("No expenses yet.")}</p>}</Section>
          <Section title={t("Daily sales")}>{summary.daily_trend.length ? summary.daily_trend.map(row => <p key={row.date} className="flex justify-between gap-3 border-b py-2 text-sm"><span>{row.date} · {row.sales_count}</span><span>₹{row.revenue}</span></p>) : <p className="text-sm text-slate-500">{t("No sales in this period.")}</p>}</Section>
        </div>
      </>}
      {tab === "sales" && salesQuery.hasNextPage && <MoreButton label={language === "hi" ? "और बिक्री दिखाएँ" : "Load more sales"} loading={salesQuery.isFetchingNextPage} onClick={() => void salesQuery.fetchNextPage()} />}
      {tab === "expenses" && expensesQuery.hasNextPage && <MoreButton label={language === "hi" ? "और खर्च दिखाएँ" : "Load more expenses"} loading={expensesQuery.isFetchingNextPage} onClick={() => void expensesQuery.fetchNextPage()} />}
      {tab === "purchases" && purchasesQuery.hasNextPage && <MoreButton label={language === "hi" ? "और खरीद दिखाएँ" : "Load more purchases"} loading={purchasesQuery.isFetchingNextPage} onClick={() => void purchasesQuery.fetchNextPage()} />}
      {tab === "credit" && balancesQuery.hasNextPage && <MoreButton label={language === "hi" ? "और बकाया दिखाएँ" : "Load more balances"} loading={balancesQuery.isFetchingNextPage} onClick={() => void balancesQuery.fetchNextPage()} />}
    </div>
    </div>
    </div>
    {quickSearchOpen && <div className="fixed inset-0 z-[70] flex items-start justify-center bg-[#172b24]/45 px-4 pt-[12dvh]" onMouseDown={event => { if (event.target === event.currentTarget) setQuickSearchOpen(false); }}><div role="dialog" aria-modal="true" aria-label="Find a shop page" onKeyDown={event => { if (event.key === "Escape") setQuickSearchOpen(false); }} className="dm-card w-full max-w-lg overflow-hidden shadow-2xl"><div className="flex items-center gap-3 border-b border-[#e2e8e4] p-4"><Search size={19} className="text-[#065f46]" /><input ref={quickSearchRef} aria-label="Find a shop page" value={quickSearchText} onChange={event => setQuickSearchText(event.target.value)} placeholder="Search pages…" className="min-w-0 flex-1 bg-transparent text-sm outline-none" /><button type="button" onClick={() => setQuickSearchOpen(false)} className="rounded-lg px-2 py-1 text-xs font-bold text-[#64748b] hover:bg-[#f8faf7]">Esc</button></div><nav aria-label="Search results" className="business-scroll max-h-[50dvh] overflow-y-auto p-2">{[
      ...tabs.map(item => ({ label: item.label, href: item.id === "overview" ? `${root}/operations` : `${root}/operations/${item.id}` })),
      { label: "Business assistant", href: `${root}/assistant` },
      { label: "Demand forecasts", href: `${root}/forecasts` },
      { label: "Smart Purchase Planner", href: `${root}/planner` },
      { label: "Notifications", href: `${root}/notifications` },
      { label: "Shop access", href: root },
    ].filter(item => t(item.label).toLocaleLowerCase().includes(quickSearchText.toLocaleLowerCase())).map(item => <Link key={item.href} href={item.href} onClick={() => setQuickSearchOpen(false)} className="flex items-center justify-between rounded-lg px-3 py-3 text-sm font-semibold hover:bg-[#eaf7ef] hover:text-[#065f46]">{t(item.label)}<ChevronRight size={15} /></Link>)}{![...tabs.map(item => item.label), "Business assistant", "Demand forecasts", "Smart Purchase Planner", "Notifications", "Shop access"].some(label => t(label).toLocaleLowerCase().includes(quickSearchText.toLocaleLowerCase())) && <p className="p-4 text-sm text-[#64748b]">No matching pages.</p>}</nav></div></div>}
  </main>;
}
