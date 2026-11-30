"use client";

import { FormEvent, useEffect, useState } from "react";
import Link from "next/link";
import { businessApi, type Product, type Shop } from "@/lib/api-client";

type Member = { id: string; user_id: string; role: string };

export function ShopDetail({ shopId, view = "access" }: { shopId: string; view?: "access" | "settings" }) {
  const [shop, setShop] = useState<Shop | null>(null);
  const [products, setProducts] = useState<Product[]>([]);
  const [members, setMembers] = useState<Member[]>([]);
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [memberError, setMemberError] = useState("");
  const [preferenceNotice, setPreferenceNotice] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (view === "settings") {
      businessApi<Shop>(`/shops/${shopId}`).then(setShop).catch(cause => setError(cause.message));
      return;
    }
    Promise.all([
      businessApi<Shop>(`/shops/${shopId}`),
      businessApi<Product[]>(`/shops/${shopId}/products`),
      businessApi<Member[]>(`/shops/${shopId}/members`),
    ]).then(([detail, stock, people]) => { setShop(detail); setProducts(stock); setMembers(people); })
      .catch(cause => setError(cause.message));
  }, [shopId, view]);

  async function addEmployee(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMemberError("");
    try {
      const member = await businessApi<Member>(`/shops/${shopId}/members`, { method: "POST", body: JSON.stringify({ email }) });
      setMembers(current => [...current, member]);
      setEmail("");
    } catch (cause) {
      setMemberError(cause instanceof Error ? cause.message : "Could not add employee.");
    } finally {
      setBusy(false);
    }
  }

  async function saveAssistantPreferences(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setBusy(true); setPreferenceNotice("");
    try {
      const updated = await businessApi<Shop>(`/shops/${shopId}/assistant-preferences`, {
        method: "PATCH", body: JSON.stringify({
          confirmation_mode: String(data.get("confirmation_mode")),
          quick_action_limit: String(data.get("quick_action_limit")),
        }),
      });
      setShop(updated);
      setPreferenceNotice("Assistant preferences saved.");
    } catch (cause) {
      setPreferenceNotice(cause instanceof Error ? cause.message : "Could not save preferences.");
    } finally { setBusy(false); }
  }

  return <main className="mx-auto max-w-6xl px-5 py-10 md:px-8 md:py-12">
    {view === "access" && <Link href="/shops" className="text-sm font-bold text-[#065f46]">← Switch shop</Link>}
    {view === "settings" && <><p className="dm-eyebrow">Shop preferences</p><h1 className="mt-1 text-2xl font-extrabold tracking-tight sm:text-3xl">Settings</h1></>}
    {error && <p role="alert" className="mt-6 rounded-xl bg-red-50 p-4 text-red-700">{error}</p>}
    {!shop && !error && <div className="dm-skeleton mt-6 h-64" aria-label="Loading shop" />}
    {shop && <>{view === "access" && <div className="mt-8 rounded-[24px] bg-[#065f46] p-8 text-white"><p className="text-sm text-[#bde6ce]">{shop.category} · {shop.location}</p><h1 className="mt-3 text-3xl font-extrabold tracking-tight md:text-4xl">{shop.name}</h1><p className="mt-3 text-sm text-[#bde6ce]">{shop.role === "owner" ? "Owner" : "Employee"} · {shop.currency} · {shop.preferred_language === "hi" ? "Hindi" : "English"}</p>{shop.is_demo && <p className="mt-4 inline-block rounded-lg bg-[#fff4e3] px-3 py-2 text-xs font-bold text-[#9a5b00]">Synthetic demo data · ₹{shop.demo_purchase_budget} purchase-planning scenario</p>}<div><Link href={`/shops/${shopId}/operations`} className="mt-6 inline-flex min-h-11 items-center rounded-xl bg-white px-5 py-2.5 text-sm font-bold text-[#065f46] hover:bg-[#eaf7ef]">Open dashboard →</Link></div></div>}
      {view === "settings" && <><p className="mt-2 text-sm text-[#64748b]">Preferences for {shop.name}.</p>{shop.role !== "owner" && <p className="mt-3 text-sm text-[#64748b]">Only the shop owner can change assistant settings.</p>}</>}
      {view === "settings" && shop.role === "owner" && <section className="dm-card mt-10 p-6"><h2 className="text-xl font-bold">Assistant confirmations</h2><p className="mt-2 text-sm text-[#64748b]">Quick Action records one clear, routine transaction without a preview. Larger or sensitive changes still need review.</p><form key={`${shop.confirmation_mode}-${shop.quick_action_limit}`} onSubmit={saveAssistantPreferences} className="mt-5 grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end"><label className="text-sm">Mode<select name="confirmation_mode" defaultValue={shop.confirmation_mode} className="dm-input mt-1"><option value="always">Review every change</option><option value="quick">Quick Action for simple changes</option></select></label><label className="text-sm">Quick Action limit (₹)<input name="quick_action_limit" type="number" min="0" step="0.01" required defaultValue={shop.quick_action_limit} className="dm-input mt-1" /></label><button disabled={busy} className="dm-button">Save</button></form>{preferenceNotice && <p role="status" className="mt-3 text-sm text-[#065f46]">{preferenceNotice}</p>}</section>}
      {view === "access" && <section className="mt-10"><h2 className="text-xl font-extrabold">Current inventory</h2><p className="mt-2 text-sm text-[#64748b]">Your products are scoped to this shop.</p><div className="dm-card mt-5 overflow-x-auto"><table className="dm-table min-w-[600px]"><thead><tr><th>Product</th><th>SKU</th><th>Available</th><th>Selling price</th><th>Expiry</th></tr></thead><tbody>{products.map(product => <tr key={product.id}><td className="font-semibold">{product.name}</td><td>{product.sku}</td><td>{product.quantity} {product.unit}</td><td>₹{product.selling_price}</td><td>{product.expiry_date ?? "—"}</td></tr>)}</tbody></table>{products.length === 0 && <p className="p-5 text-sm text-[#64748b]">No products yet.</p>}</div></section>}
      {view === "access" && <section className="dm-card mt-10 p-6"><h2 className="text-xl font-bold">Shop access</h2><p className="mt-2 text-sm text-[#64748b]">{members.length} member{members.length === 1 ? "" : "s"} · Only owners can add employees.</p>{shop.role === "owner" && <form onSubmit={addEmployee} className="mt-5 flex flex-wrap gap-3"><input required type="email" value={email} onChange={event => setEmail(event.target.value)} placeholder="Employee’s registered email" aria-label="Employee’s registered email" className="dm-input min-w-64 flex-1" /><button disabled={busy} className="dm-button">Add employee</button></form>}{memberError && <p role="alert" className="mt-3 text-sm text-red-700">{memberError}</p>}</section>}
    </>}
  </main>;
}
