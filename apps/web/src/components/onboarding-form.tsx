"use client";

import { ChangeEvent, FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import Papa from "papaparse";
import { z } from "zod";
import { businessApi, type Shop } from "@/lib/api-client";

type OpeningProduct = {
  sku: string;
  name: string;
  category: string;
  unit: string;
  purchase_price: string;
  selling_price: string;
  quantity: string;
  minimum_stock: string;
  expiry_date: string;
};

const csvRow = z.object({
  sku: z.string().trim().min(1),
  name: z.string().trim().min(1),
  category: z.string().default(""),
  unit: z.string().min(1).default("piece"),
  purchase_price: z.coerce.number().nonnegative(),
  selling_price: z.coerce.number().nonnegative(),
  quantity: z.coerce.number().nonnegative().default(0),
  minimum_stock: z.coerce.number().nonnegative().default(0),
  expiry_date: z.string().default(""),
});

const emptyProduct: OpeningProduct = {
  sku: "", name: "", category: "", unit: "piece", purchase_price: "0",
  selling_price: "0", quantity: "0", minimum_stock: "0", expiry_date: "",
};

export function OnboardingForm({ ownerName }: { ownerName: string }) {
  const router = useRouter();
  const [name, setName] = useState("");
  const [category, setCategory] = useState("Kirana");
  const [location, setLocation] = useState("");
  const [language, setLanguage] = useState("hi");
  const [open, setOpen] = useState("09:00");
  const [close, setClose] = useState("21:00");
  const [categories, setCategories] = useState("Staples, Dairy, Snacks");
  const [products, setProducts] = useState<OpeningProduct[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function updateProduct(index: number, key: keyof OpeningProduct, value: string) {
    setProducts(current => current.map((item, itemIndex) => itemIndex === index ? { ...item, [key]: value } : item));
  }

  function importCsv(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    setError("");
    Papa.parse<Record<string, string>>(file, {
      header: true,
      skipEmptyLines: true,
      complete: result => {
        const firstError = result.errors[0];
        if (firstError) {
          setError(`CSV error on row ${(firstError.row ?? 0) + 2}: ${firstError.message}`);
          return;
        }
        const imported: OpeningProduct[] = [];
        for (const [index, row] of result.data.entries()) {
          const parsed = csvRow.safeParse(row);
          if (!parsed.success) {
            setError(`CSV row ${index + 2} needs SKU, name, unit and valid prices.`);
            return;
          }
          imported.push(Object.fromEntries(Object.entries(parsed.data).map(([key, value]) => [key, String(value)])) as OpeningProduct);
        }
        if (products.length + imported.length > 500) {
          setError("Import at most 500 opening products.");
          return;
        }
        setProducts(current => [...current, ...imported]);
      },
      error: error => setError(error.message),
    });
    event.target.value = "";
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const shop = await businessApi<Shop>("/shops", {
        method: "POST",
        body: JSON.stringify({
          name, category, owner_name: ownerName, location, preferred_language: language,
          currency: "INR", opening_hours: { open, close },
          categories: categories.split(",").map(value => value.trim()).filter(Boolean),
          initial_products: products.map(product => ({
            ...product,
            category: product.category || null,
            expiry_date: product.expiry_date || null,
          })),
        }),
      });
      router.push(`/shops/${shop.id}`);
      router.refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create shop.");
    } finally {
      setBusy(false);
    }
  }

  return <form onSubmit={submit} className="mx-auto max-w-4xl space-y-8 rounded-3xl border border-teal-100 bg-white p-6 md:p-10">
    <div><h1 className="text-3xl font-bold">Set up your shop</h1><p className="mt-2 text-slate-600">Add the essentials now. You can manage sales, stock, suppliers and credit in the business workspace after creating your shop.</p><Link href="/voice/setup" className="mt-3 inline-block text-sm font-semibold text-teal-800 underline">Set up Wispr Flow voice input</Link></div>
    <div className="grid gap-5 md:grid-cols-2">
      <label className="text-sm font-medium">Shop name<input required maxLength={120} value={name} onChange={event => setName(event.target.value)} className="mt-2 w-full rounded-xl border p-3" /></label>
      <label className="text-sm font-medium">Shop category<input required value={category} onChange={event => setCategory(event.target.value)} className="mt-2 w-full rounded-xl border p-3" /></label>
      <label className="text-sm font-medium">Location<input required value={location} onChange={event => setLocation(event.target.value)} className="mt-2 w-full rounded-xl border p-3" /></label>
      <label className="text-sm font-medium">Preferred language<select value={language} onChange={event => setLanguage(event.target.value)} className="mt-2 w-full rounded-xl border p-3"><option value="hi">Hindi</option><option value="en">English</option></select></label>
      <label className="text-sm font-medium">Opens at<input required type="time" value={open} onChange={event => setOpen(event.target.value)} className="mt-2 w-full rounded-xl border p-3" /></label>
      <label className="text-sm font-medium">Closes at<input required type="time" value={close} onChange={event => setClose(event.target.value)} className="mt-2 w-full rounded-xl border p-3" /></label>
    </div>
    <label className="block text-sm font-medium">Initial product categories<input value={categories} onChange={event => setCategories(event.target.value)} placeholder="Staples, Dairy, Snacks" className="mt-2 w-full rounded-xl border p-3" /><span className="mt-1 block text-xs text-slate-500">Separate category names with commas.</span></label>
    <div className="border-t pt-6"><h2 className="text-xl font-bold">Opening inventory</h2><p className="mt-2 text-sm text-slate-600">Add products individually or import a CSV with headers: sku, name, category, unit, purchase_price, selling_price, quantity, minimum_stock, expiry_date.</p>
      <div className="mt-4 flex flex-wrap gap-3"><button type="button" onClick={() => setProducts(current => [...current, { ...emptyProduct }])} className="rounded-xl border border-teal-300 px-4 py-2 font-semibold text-teal-900">Add product</button><label className="cursor-pointer rounded-xl border border-teal-300 px-4 py-2 font-semibold text-teal-900">Import product CSV<input type="file" accept=".csv,text/csv" onChange={importCsv} className="sr-only" /></label></div>
      {products.map((product, index) => <div key={index} className="mt-4 grid gap-3 rounded-xl bg-slate-50 p-4 md:grid-cols-4">
        {(["sku", "name", "category", "unit", "purchase_price", "selling_price", "quantity", "minimum_stock", "expiry_date"] as const).map(key => <label key={key} className="text-xs font-medium">{key.replaceAll("_", " ")}<input type={key === "expiry_date" ? "date" : ["purchase_price", "selling_price", "quantity", "minimum_stock"].includes(key) ? "number" : "text"} step={key === "quantity" || key === "minimum_stock" ? "0.001" : "0.01"} min={key.includes("price") || key.includes("stock") || key === "quantity" ? "0" : undefined} required={!["category", "expiry_date"].includes(key)} value={product[key]} onChange={event => updateProduct(index, key, event.target.value)} className="mt-1 w-full rounded-lg border p-2 text-sm" /></label>)}
        <button type="button" onClick={() => setProducts(current => current.filter((_, itemIndex) => itemIndex !== index))} className="self-end text-sm text-red-700">Remove</button>
      </div>)}
    </div>
    {error && <p role="alert" className="rounded-xl bg-red-50 p-3 text-red-700">{error}</p>}
    <button disabled={busy} className="rounded-xl bg-teal-800 px-7 py-3 font-semibold text-white disabled:opacity-50">{busy ? "Creating shop…" : "Create shop"}</button>
  </form>;
}
