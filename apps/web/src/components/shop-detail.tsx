"use client";

import { FormEvent, useEffect, useState } from "react";
import Link from "next/link";
import { businessApi, type Product, type Shop } from "@/lib/api-client";

type Member = { id: string; user_id: string; role: string };

export function ShopDetail({ shopId }: { shopId: string }) {
  const [shop, setShop] = useState<Shop | null>(null);
  const [products, setProducts] = useState<Product[]>([]);
  const [members, setMembers] = useState<Member[]>([]);
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [memberError, setMemberError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Promise.all([
      businessApi<Shop>(`/shops/${shopId}`),
      businessApi<Product[]>(`/shops/${shopId}/products`),
      businessApi<Member[]>(`/shops/${shopId}/members`),
    ]).then(([detail, stock, people]) => { setShop(detail); setProducts(stock); setMembers(people); })
      .catch(cause => setError(cause.message));
  }, [shopId]);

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

  return <main className="mx-auto max-w-5xl px-6 py-12">
    <Link href="/shops" className="text-sm font-semibold text-teal-800">← Switch shop</Link>
    {error && <p role="alert" className="mt-6 rounded-xl bg-red-50 p-4 text-red-700">{error}</p>}
    {!shop && !error && <p className="mt-6">Loading shop…</p>}
    {shop && <><div className="mt-8 rounded-3xl bg-teal-900 p-8 text-white"><p className="text-teal-100">{shop.category} · {shop.location}</p><h1 className="mt-3 text-4xl font-bold">{shop.name}</h1><p className="mt-3 text-teal-100">{shop.role === "owner" ? "Owner" : "Employee"} · {shop.currency} · {shop.preferred_language === "hi" ? "Hindi" : "English"}</p>{shop.is_demo && <p className="mt-4 rounded-lg bg-amber-100 px-3 py-2 text-sm text-amber-900">Synthetic demo data · ₹{shop.demo_purchase_budget} purchase-planning scenario</p>}<Link href={`/shops/${shopId}/operations`} className="mt-6 inline-block rounded-xl bg-white px-5 py-3 font-semibold text-teal-900">Open dashboard</Link></div>
      <section className="mt-10"><h2 className="text-2xl font-bold">Current inventory</h2><p className="mt-2 text-slate-600">Your products are scoped to this shop.</p><div className="mt-5 overflow-x-auto rounded-2xl border bg-white"><table className="w-full min-w-[600px] text-left text-sm"><thead className="bg-slate-50"><tr><th className="p-4">Product</th><th className="p-4">SKU</th><th className="p-4">Available</th><th className="p-4">Selling price</th><th className="p-4">Expiry</th></tr></thead><tbody>{products.map(product => <tr key={product.id} className="border-t"><td className="p-4 font-medium">{product.name}</td><td className="p-4">{product.sku}</td><td className="p-4">{product.quantity} {product.unit}</td><td className="p-4">₹{product.selling_price}</td><td className="p-4">{product.expiry_date ?? "—"}</td></tr>)}</tbody></table>{products.length === 0 && <p className="p-5 text-slate-500">No products yet.</p>}</div></section>
      <section className="mt-10 rounded-2xl border bg-white p-6"><h2 className="text-xl font-bold">Shop access</h2><p className="mt-2 text-sm text-slate-600">{members.length} member{members.length === 1 ? "" : "s"} · Only owners can add employees.</p>{shop.role === "owner" && <form onSubmit={addEmployee} className="mt-5 flex flex-wrap gap-3"><input required type="email" value={email} onChange={event => setEmail(event.target.value)} placeholder="Employee’s registered email" className="min-w-64 flex-1 rounded-xl border p-3" /><button disabled={busy} className="rounded-xl bg-teal-800 px-5 py-3 font-semibold text-white disabled:opacity-50">Add employee</button></form>}{memberError && <p role="alert" className="mt-3 text-sm text-red-700">{memberError}</p>}</section>
    </>}
  </main>;
}
