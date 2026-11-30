"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { Check, CircleHelp, Maximize2, MessageCircle, Plus, RotateCcw, Send, Square, Volume2, VolumeX, X } from "lucide-react";
import { businessApi, businessStream, type Shop } from "@/lib/api-client";
import { useAssistantSpeech } from "@/lib/use-assistant-speech";
import { ShopPageHeader } from "@/components/shop-page-header";

type Conversation = { id: string; title: string; pending_request_id: string | null; updated_at: string };
type Card = { kind: string; label: string; data: Record<string, unknown> };
type Message = { id: string; role: "user" | "assistant"; content: string; cards: Card[] };
type Step = { index: number; kind: string; label: string; items?: { name: string; quantity: string; unit: string }[]; total?: string; data: Record<string, unknown> };
type Pending = { status: string; request_id: string; text: string; steps: Step[]; cards: Card[] };
type Detail = Conversation & { messages: Message[]; pending: Pending | null };
type Edit = { index: number; quantity?: number; amount?: number; payment_method?: "cash" | "upi" | "credit" };

const suggestions = [
  "How much did I sell today?",
  "Which product made the most profit this month?",
  "What is running low in stock?",
  "I sold 2 kg rice for ₹120",
  "Add a new product called Basmati Rice",
  "Add a new customer named Ramesh Kumar",
  "मैंने आज कितनी बिक्री की?",
];
const hindiSuggestions = [
  "मैंने आज कितनी बिक्री की?",
  "इस महीने किस सामान से सबसे ज़्यादा मुनाफ़ा हुआ?",
  "कौन सा सामान कम बचा है?",
  "मैंने 2 किलो चावल ₹120 में बेचे",
];
const field = "dm-input";

function CardView({ card, hindi, shopId }: { card: Card; hindi: boolean; shopId: string }) {
  const data = card.data;
  const rows = (data.products ?? data.customers ?? data.quotes) as Record<string, unknown>[] | undefined;
  const trend = data.daily_trend as { date: string; revenue: string }[] | undefined;
  const forecasts = data.forecasts as { product_name: string; expected_demand: string | null; unit: string; data_sufficiency: string }[] | undefined;
  const planItems = card.kind === "purchase_plan" ? data.items as { product_name: string; quantity: string; unit: string; investment: string }[] | undefined : undefined;
  const saleItems = card.kind === "sale" ? data.items as { product_name: string; quantity: string; unit: string }[] | undefined : undefined;
  const payments = data.payments as { method: string; amount: string }[] | undefined;
  return <div className="mt-3 rounded-xl border border-[#cce7d7] bg-[#f2faf5] p-3 text-sm text-[#172b24]">
    <p className="font-bold text-[#065f46]">{card.label}</p>
    {saleItems && <div className="mt-2 space-y-1"><p>{saleItems.map(item => `${item.product_name} ${item.quantity} ${item.unit}`).join(" · ")}</p><p>{hindi ? "कुल बिक्री" : "Total sale"}: ₹{String(data.total_amount)}{payments?.length ? ` · ${payments.map(payment => `${payment.method.toUpperCase()} ₹${payment.amount}`).join(", ")}` : ""}</p>{data.gross_profit !== undefined && <p>{hindi ? "सकल लाभ" : "Gross profit"}: ₹{String(data.gross_profit)}</p>}</div>}
    {card.kind === "purchase_create" && <p className="mt-2">{hindi ? "कुल खरीद" : "Purchase total"}: ₹{String(data.total_amount)} · {String(data.status)}</p>}
    {card.kind === "product_create" && <p className="mt-2">{hindi ? "नया सामान" : "New product"}: {String(data.name)} · {String(data.quantity ?? 0)} {String(data.unit)} · {hindi ? "आईडी" : "ID"}: {String(data.id)}</p>}
    {card.kind === "customer_create" && <p className="mt-2">{hindi ? "नया ग्राहक" : "New customer"}: {String(data.name)} · {hindi ? "आईडी" : "ID"}: {String(data.id)}</p>}
    {(card.kind === "sale" || card.kind === "expense") && <Link href={`/shops/${shopId}/operations/${card.kind === "sale" ? "sales" : "expenses"}`} className="mt-2 inline-block font-semibold text-teal-800 underline">{hindi ? "सुधार या रद्द करने के विकल्प देखें" : "Review or reverse this record"}</Link>}
    {data.revenue !== undefined && <div className="mt-2 flex flex-wrap gap-3 text-slate-700"><span>{hindi ? "बिक्री" : "Sales"}: ₹{String(data.revenue)}</span><span>{hindi ? "सकल मुनाफ़ा" : "Gross profit"}: ₹{String(data.gross_profit)}</span><span>{hindi ? "लेनदेन" : "Transactions"}: {String(data.sales_count)}</span></div>}
    {data.outstanding !== undefined && <p className="mt-2">{String(data.customer_name)}: ₹{String(data.outstanding)}</p>}
    {rows && <div className="mt-2 space-y-1">{rows.length ? rows.slice(0, 12).map((row, i) => <p key={i} className="flex justify-between gap-3 border-t border-teal-100 pt-1"><span>{String(row.name ?? row.customer_name ?? row.supplier ?? (hindi ? "सामान" : "Item"))}</span><span>{card.kind === "top_product" ? `₹${row.gross_profit} ${hindi ? "सकल मुनाफ़ा" : "gross profit"}` : row.quantity !== undefined ? `${row.quantity} ${row.unit ?? ""}` : row.price !== undefined ? `₹${row.price}` : row.outstanding !== undefined ? `₹${row.outstanding}` : ""}</span></p>) : <p>{hindi ? "कोई रिकॉर्ड नहीं मिला।" : "No matching records."}</p>}</div>}
    {forecasts && <div className="mt-2 space-y-1">{forecasts.slice(0, 8).map(row => <p key={row.product_name} className="flex justify-between gap-2 border-t border-teal-100 pt-1"><span>{row.product_name}</span><span>{row.expected_demand === null ? (hindi ? "पर्याप्त पुराना डेटा नहीं" : "Insufficient history") : `${row.expected_demand} ${row.unit} · ${row.data_sufficiency}`}</span></p>)}</div>}
    {planItems && <div className="mt-2 space-y-1"><p>{hindi ? "निवेश" : "Investment"}: ₹{String(data.total_investment)} / ₹{String(data.budget)} · {hindi ? "अनुमानित अतिरिक्त मुनाफ़ा" : "Expected incremental profit"}: ₹{String(data.expected_incremental_profit)}</p>{planItems.slice(0, 8).map(row => <p key={row.product_name} className="flex justify-between gap-2 border-t border-teal-100 pt-1"><span>{row.product_name}</span><span>{row.quantity} {row.unit} · ₹{row.investment}</span></p>)}{typeof data.shop_id === "string" && <Link href={`/shops/${data.shop_id}/planner`} className="mt-2 inline-block font-semibold text-teal-800 underline">{hindi ? "सहेजी योजना देखें" : "Review saved plan"}</Link>}</div>}
    {trend && trend.length > 0 && <div className="mt-3 flex h-16 items-end gap-1" aria-label="Daily sales trend">{trend.slice(-14).map((day, i) => {
      const max = Math.max(1, ...trend.map(item => Number(item.revenue)));
      return <div key={`${day.date}-${i}`} title={`${day.date}: ₹${day.revenue}`} className="min-w-2 flex-1 rounded-t bg-teal-600" style={{ height: `${Math.max(4, Number(day.revenue) / max * 100)}%` }} />;
    })}</div>}
  </div>;
}

export function AssistantWorkspace({ shopId, compact = false, onClose, initialPrompt = "" }: { shopId: string; compact?: boolean; onClose?: () => void; initialPrompt?: string }) {
  const root = `/shops/${shopId}`;
  const apiRoot = `${root}/assistant`;
  const [shop, setShop] = useState<Shop | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [text, setText] = useState(initialPrompt);
  const [displayLanguage, setDisplayLanguage] = useState<"en" | "hi" | null>(null);
  const [busy, setBusy] = useState(false);
  const [streaming, setStreaming] = useState("");
  const [error, setError] = useState("");
  const [edits, setEdits] = useState<Record<number, Edit>>({});
  const [inputFocused, setInputFocused] = useState(false);
  const messagesRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const speech = useAssistantSpeech();
  const queryClient = useQueryClient();

  async function refreshBusinessData() {
    const scopedKeys = new Set([
      "dashboard-recent-sales", "forecasts", "purchase-plan", "planner-products",
      "notification-inbox", "notification-preferences",
    ]);
    await queryClient.invalidateQueries({ predicate: query =>
      (query.queryKey[0] === "business" && query.queryKey[1] === shopId) ||
      (scopedKeys.has(String(query.queryKey[0])) && query.queryKey[1] === shopId),
    });
  }

  async function refresh(conversationId?: string) {
    const [items, current] = await Promise.all([
      businessApi<Conversation[]>(`${apiRoot}/conversations`),
      conversationId ? businessApi<Detail>(`${apiRoot}/conversations/${conversationId}`) : Promise.resolve(null),
    ]);
    setConversations(items);
    if (current) setDetail(current);
  }

  useEffect(() => {
    let live = true;
    Promise.all([businessApi<Shop>(root), businessApi<Conversation[]>(`${apiRoot}/conversations`)])
      .then(async ([s, items]) => {
        if (!live) return;
        setShop(s);
        setConversations(items);
        if (items[0]) {
          const current = await businessApi<Detail>(`${apiRoot}/conversations/${items[0].id}`);
          if (live) { setSelected(items[0].id); setDetail(current); }
        }
      })
      .catch(exc => { if (live) setError(String(exc)); });
    return () => { live = false; };
  }, [root, apiRoot]);

  useEffect(() => {
    const box = messagesRef.current;
    if (!box) return;
    const hasContent = Boolean(detail?.messages.length || streaming || detail?.pending);
    box.scrollTo({ top: hasContent ? box.scrollHeight : 0, behavior: hasContent ? "smooth" : "auto" });
  }, [detail?.messages.length, streaming, detail?.pending]);

  useEffect(() => { if (compact) inputRef.current?.focus({ preventScroll: true }); }, [compact]);
  useEffect(() => {
    const saved = window.localStorage.getItem(`dukaan-language-${shopId}`);
    if (saved === "en" || saved === "hi") Promise.resolve().then(() => setDisplayLanguage(saved));
  }, [shopId]);

  async function openConversation(id: string) {
    setError("");
    speech.stop();
    setSelected(id);
    setEdits({});
    try { setDetail(await businessApi<Detail>(`${apiRoot}/conversations/${id}`)); }
    catch (exc) { setError(String(exc)); }
  }

  async function newConversation() {
    setError("");
    speech.stop();
    try {
      const row = await businessApi<Conversation>(`${apiRoot}/conversations`, { method: "POST", body: JSON.stringify({}) });
      setConversations(items => [row, ...items]);
      await openConversation(row.id);
    } catch (exc) { setError(String(exc)); }
  }

  async function sendMessage(event?: FormEvent, suggested?: string) {
    event?.preventDefault();
    const message = (suggested ?? text).trim();
    if (!message || busy) return;
    speech.stop();
    setBusy(true); setError(""); setStreaming(""); setText("");
    let operationFinished = false;
    try {
      let id = selected;
      if (!id) {
        const row = await businessApi<Conversation>(`${apiRoot}/conversations`, { method: "POST", body: JSON.stringify({}) });
        id = row.id; setSelected(id); setConversations(items => [row, ...items]);
      }
      setDetail(current => current ? { ...current, messages: [...current.messages, { id: crypto.randomUUID(), role: "user", content: message, cards: [] }] } : current);
      let spokenText = "";
      let spokenLanguage = "";
      let completed = false;
      await businessStream(`${apiRoot}/conversations/${id}/messages/stream`, { request_id: crypto.randomUUID(), text: message }, (name, payload) => {
        if (name === "delta") setStreaming(value => value + String(payload.text ?? ""));
        if (name === "error") throw new Error(String(payload.detail ?? "Assistant request failed"));
        if (name === "mutation") completed = true;
        if (name === "done") { spokenText = String(payload.text ?? ""); spokenLanguage = String(payload.language ?? ""); completed = payload.status === "completed"; }
      });
      operationFinished = true;
      const sync = await Promise.allSettled([refresh(id), ...(completed ? [refreshBusinessData()] : [])]);
      if (sync.some(result => result.status === "rejected")) {
        setError(hindi ? "जवाब दर्ज हो गया, लेकिन पेज ताज़ा नहीं हो सका। फिर से खोलें।" : "The response was saved, but the page could not refresh. Reopen it to see current data.");
      }
      setEdits({});
      setStreaming("");
      if (spokenText) speech.speak(spokenText, spokenLanguage);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
      if (!operationFinished) setText(message);
      if (selected) await refresh(selected).catch(() => undefined);
    } finally { setBusy(false); }
  }

  function updateEdit(index: number, key: keyof Edit, value: string) {
    setEdits(current => {
      const copy = { ...current };
      const item = { ...(copy[index] ?? { index }) };
      if (!value) delete (item as Record<string, unknown>)[key];
      else (item as Record<string, unknown>)[key] = key === "payment_method" ? value : Number(value);
      copy[index] = item;
      return copy;
    });
  }

  async function decide(decision: "approve" | "reject") {
    if (!selected || !detail?.pending || busy) return;
    setBusy(true); setError("");
    try {
      const response = await businessApi<{ text: string; language?: string; status: string }>(`${apiRoot}/conversations/${selected}/requests/${detail.pending.request_id}/resume`, {
        method: "POST", body: JSON.stringify({ decision, edits: decision === "approve" ? Object.values(edits).filter(item => Object.keys(item).length > 1) : [] }),
      });
      setEdits({});
      const sync = await Promise.allSettled([refresh(selected),
        ...(response.status === "completed" ? [refreshBusinessData()] : [])]);
      if (sync.some(result => result.status === "rejected")) {
        setError(hindi ? "बदलाव दर्ज हो गया, लेकिन पेज ताज़ा नहीं हो सका। फिर से खोलें।" : "The decision was saved, but the page could not refresh. Reopen it to see current data.");
      }
      speech.speak(response.text, response.language);
    } catch (exc) { setError(exc instanceof Error ? exc.message : String(exc)); }
    finally { setBusy(false); }
  }

  const hindi = (displayLanguage ?? shop?.preferred_language) === "hi";
  return <div className={compact ? "flex h-full min-h-0 flex-col bg-[#f8faf7] text-[#172b24]" : "min-h-screen bg-[#f8faf7] text-[#172b24]"}>
    {compact ? <header className="border-b border-[#e2e8e4] bg-white px-3 py-2"><div className="flex items-center gap-3"><div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-[#065f46] text-white"><MessageCircle size={21} /></div><div className="min-w-0 flex-1"><h1 className="text-base font-bold">{hindi ? "व्यापार सहायक" : "Business assistant"}</h1><p className="truncate text-xs text-[#64748b]">{shop?.name ?? "DukaanMitra"} · Hindi, English, Hinglish</p></div><Link href={`${root}/assistant`} onClick={onClose} className="rounded-lg p-2 text-[#065f46] hover:bg-[#eaf7ef]" aria-label="Open full assistant page"><Maximize2 size={18} /></Link><button type="button" onClick={onClose} className="rounded-lg p-2 text-[#64748b] hover:bg-[#f8faf7]" aria-label="Close assistant"><X size={20} /></button></div></header> : <ShopPageHeader shopId={shopId} title={hindi ? "व्यापार सहायक" : "Business assistant"} subtitle={shop?.name ?? "Your shop"} icon={MessageCircle} active="assistant" hindi={hindi} />}
    <main className={compact ? "flex min-h-0 flex-1 flex-col gap-2 p-2" : "mx-auto grid max-w-7xl gap-5 p-4 md:p-6 lg:grid-cols-[280px_minmax(0,1fr)]"}>
      {compact ? <div className="flex shrink-0 items-center gap-2"><button type="button" onClick={newConversation} className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-[#065f46] text-white hover:bg-[#064e3b]" aria-label={hindi ? "नई बातचीत" : "New conversation"}><Plus size={19} /></button><select aria-label={hindi ? "बातचीत चुनें" : "Choose conversation"} value={selected ?? ""} onChange={event => { if (event.target.value) void openConversation(event.target.value); else { setSelected(null); setDetail(null); } }} className="dm-input min-w-0 flex-1"><option value="">{hindi ? "नई बातचीत" : "New conversation"}</option>{conversations.map(item => <option key={item.id} value={item.id}>{item.title}{item.pending_request_id ? hindi ? " · मंज़ूरी बाकी" : " · Awaiting approval" : ""}</option>)}</select><Link href="/voice/setup" className="rounded-lg border border-[#e2e8e4] p-2 text-[#065f46]" aria-label={hindi ? "बोलकर लिखने की मदद" : "Voice setup"}><CircleHelp size={17} /></Link></div> : <aside className="dm-card p-3 lg:min-h-[75vh]"><button onClick={newConversation} className="dm-button w-full"><Plus size={18} /> {hindi ? "नई बातचीत" : "New conversation"}</button><h2 className="dm-eyebrow mt-6 px-2">{hindi ? "बातचीत" : "Conversations"}</h2><div className="mt-2 flex gap-2 overflow-x-auto lg:block lg:space-y-1">{conversations.map(item => <button key={item.id} onClick={() => openConversation(item.id)} className={`min-w-40 rounded-xl px-3 py-2 text-left text-sm lg:w-full ${selected === item.id ? "bg-[#eaf7ef] font-bold text-[#065f46]" : "hover:bg-[#f8faf7]"}`}><span className="block truncate">{item.title}</span>{item.pending_request_id && <span className="text-xs text-[#d97706]">{hindi ? "मंज़ूरी बाकी" : "Awaiting approval"}</span>}</button>)}</div><div className="mt-5 rounded-xl border border-[#e2e8e4] bg-[#f8faf7] p-3 text-sm"><p className="font-bold">{hindi ? "बोलकर लिखें" : "Dictate with Wispr Flow"}</p><p className="mt-1 text-xs leading-6 text-[#64748b]">{hindi ? "नीचे संदेश बॉक्स चुनें, Flow का शॉर्टकट दबाएँ, फिर लिखे हुए शब्द जाँचें।" : "Focus the message box, use your Flow shortcut, then review the inserted words."}</p><Link href="/voice/setup" className="mt-2 inline-block text-xs font-bold text-[#065f46] underline">{hindi ? "सेटअप देखें" : "Setup instructions"}</Link></div></aside>}
      <section className={compact ? "flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-[#e2e8e4] bg-white" : "dm-card flex min-h-[75vh] flex-col overflow-hidden"}>
        <div className={`flex items-center justify-between gap-3 border-b border-[#e2e8e4] ${compact ? "px-3 py-2" : "px-5 py-4"}`}><div className="min-w-0"><h2 className="truncate font-bold">{detail?.title ?? (hindi ? "आज मैं कैसे मदद करूँ?" : "How can I help your shop today?")}</h2><p className="text-xs text-[#64748b]">{hindi ? "बिक्री, स्टॉक, उधार, खर्च और आपूर्तिकर्ताओं के बारे में पूछें।" : "Ask about sales, stock, credit, expenses, and suppliers."}</p></div><label className="shrink-0"><span className="sr-only">Assistant display language</span><select aria-label="Assistant display language" value={hindi ? "hi" : "en"} onChange={event => { const value = event.target.value as "en" | "hi"; setDisplayLanguage(value); window.localStorage.setItem(`dukaan-language-${shopId}`, value); }} className="rounded-lg border border-[#e2e8e4] bg-white px-2 py-1.5 text-xs font-bold"><option value="en">EN</option><option value="hi">हिन्दी</option></select></label></div>
        <div ref={messagesRef} className={compact ? "min-h-0 flex-1 space-y-3 overflow-y-auto p-3" : "max-h-[62vh] min-h-[45vh] flex-1 space-y-4 overflow-y-auto p-4 md:p-6"} aria-live="polite">
          {!detail?.messages.length && (compact
            ? <div className="space-y-2"><p className="text-xs text-slate-600">{hindi ? "कोई सवाल पूछें या बिक्री दर्ज करें।" : "Ask a question or record a sale."}</p>{(hindi ? [hindiSuggestions[0], hindiSuggestions[2], hindiSuggestions[3]] : [suggestions[0], suggestions[2], suggestions[3]]).map(item => <button key={item} onClick={() => sendMessage(undefined, item)} className="block w-full rounded-xl border border-teal-200 bg-teal-50 px-3 py-2 text-left text-sm hover:bg-teal-100">{item}</button>)}</div>
            : <div className="mx-auto max-w-xl py-12 text-center"><div className="mx-auto flex size-14 items-center justify-center rounded-2xl bg-[#eaf7ef] text-[#065f46]"><MessageCircle size={28} /></div><h3 className="mt-4 text-xl font-bold">{hindi ? "अपने व्यापार साथी से बात करें" : "Talk to your business partner"}</h3><p className="mt-2 text-sm text-[#64748b]">{hindi ? "सवाल पूछें या लेनदेन दर्ज करें। सहेजने से पहले हर बदलाव आप देखेंगे।" : "Try a question or record a transaction. You will review every change before it is saved."}</p><div className="mt-6 grid gap-2 sm:grid-cols-2">{(hindi ? hindiSuggestions : suggestions.slice(0, 4)).map(item => <button key={item} onClick={() => sendMessage(undefined, item)} className="rounded-xl border border-[#cce7d7] bg-[#f2faf5] p-3 text-left text-sm hover:bg-[#eaf7ef]">{item}</button>)}</div></div>)}
          {detail?.messages.map(message => <div key={message.id} className={`max-w-[90%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${message.role === "user" ? "ml-auto bg-teal-800 text-white" : "bg-slate-100"}`}><p className="whitespace-pre-wrap">{message.content}</p>{message.cards?.map((card, index) => <CardView key={index} card={card} hindi={hindi} shopId={shopId} />)}{message.role === "assistant" && speech.supported && <button type="button" onClick={() => speech.speak(message.content, undefined, true)} className="mt-2 inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-semibold text-teal-900 hover:bg-teal-100" aria-label={hindi ? "जवाब सुनें" : "Read this response aloud"}><Volume2 size={14} />{hindi ? "सुनें" : "Listen"}</button>}</div>)}
          {busy && streaming && <div className="max-w-[90%] rounded-2xl bg-slate-100 px-4 py-3 text-sm">{streaming}</div>}
          {busy && !streaming && <p role="status" className="text-sm text-[#64748b]">{hindi ? "जवाब तैयार हो रहा है…" : "Working…"}</p>}
          {detail?.pending && <div className="rounded-2xl border-2 border-amber-300 bg-amber-50 p-4">
            <h3 className="font-bold text-amber-950">{hindi ? "दर्ज करने से पहले जाँचें" : "Review before recording"}</h3>
            <p className="mt-1 text-sm text-amber-900">{detail.pending.text}</p>
            <div className="mt-3 space-y-3">{detail.pending.steps.map(step => <div key={step.index} className="rounded-xl border border-amber-200 bg-white p-3">
              <p className="font-semibold">{step.label}</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {!["stock_receipt", "stock_adjustment", "sale_reverse", "expense_reverse"].includes(step.kind) && <label className="text-xs text-slate-600">{hindi ? "राशि" : "Amount"} (₹)<input aria-label={`${hindi ? "राशि" : "Amount"} ${step.index + 1}`} type="number" min="0.01" step="0.01" defaultValue={step.total ?? String(step.data.amount ?? "")} onChange={event => updateEdit(step.index, "amount", event.target.value)} className={`mt-1 block w-28 ${field}`} /></label>}
                {(step.kind === "sale" || step.kind === "stock_receipt" || step.kind === "stock_adjustment" || step.kind === "purchase_create") && step.items?.length === 1 && <label className="text-xs text-slate-600">{hindi ? "मात्रा" : "Quantity"}<input aria-label={`${hindi ? "मात्रा" : "Quantity"} ${step.index + 1}`} type="number" min="0.001" step="0.001" defaultValue={step.items[0].quantity} onChange={event => updateEdit(step.index, "quantity", event.target.value)} className={`mt-1 block w-28 ${field}`} /></label>}
                {["sale", "credit_repayment", "supplier_payment"].includes(step.kind) && <label className="text-xs text-slate-600">{hindi ? "भुगतान" : "Payment"}<select aria-label={`${hindi ? "भुगतान" : "Payment"} ${step.index + 1}`} defaultValue="" onChange={event => updateEdit(step.index, "payment_method", event.target.value)} className={`mt-1 block ${field}`}><option value="">{hindi ? "सुझाव रखें" : "Keep proposed"}</option><option value="cash">{hindi ? "नकद" : "Cash"}</option><option value="upi">UPI</option>{step.kind === "sale" && <option value="credit">{hindi ? "उधार" : "Credit"}</option>}</select></label>}
              </div>
            </div>)}</div>
            <div className="mt-4 flex flex-wrap gap-2"><button disabled={busy} onClick={() => decide("approve")} className="dm-button"><Check size={17} /> {hindi ? "मंज़ूर करें" : "Approve"}</button><button disabled={busy} onClick={() => decide("reject")} className="dm-button-secondary"><X size={17} /> {hindi ? "अस्वीकार करें" : "Reject"}</button></div>
          </div>}
        </div>
        {error && <p role="alert" className="mx-4 mb-2 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
        <div className={`border-t border-slate-100 ${compact ? "px-3 pt-2" : "px-4 pt-3"}`}>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <button type="button" onClick={speech.toggle} disabled={!speech.supported} aria-pressed={speech.enabled} className="inline-flex items-center gap-2 rounded-xl border border-teal-200 px-3 py-2 font-semibold text-teal-900 disabled:cursor-not-allowed disabled:opacity-50">{speech.enabled ? <Volume2 size={17} /> : <VolumeX size={17} />}{speech.enabled ? (hindi ? "आवाज़ चालू" : "Voice on") : (hindi ? "आवाज़ बंद" : "Voice off")}</button>
            <button type="button" onClick={speech.stop} disabled={!speech.speaking} className="inline-flex items-center gap-1 rounded-xl border border-slate-200 px-3 py-2 font-semibold disabled:opacity-40"><Square size={15} />{hindi ? "रोकें" : "Stop"}</button>
            <button type="button" onClick={speech.replay} disabled={!speech.supported || !speech.lastResponse} className="inline-flex items-center gap-1 rounded-xl border border-slate-200 px-3 py-2 font-semibold disabled:opacity-40"><RotateCcw size={15} />{hindi ? "फिर सुनें" : "Replay"}</button>
            <span role="status" className="text-xs text-slate-600">{!speech.supported ? (hindi ? "इस ब्राउज़र में आवाज़ उपलब्ध नहीं है।" : "Voice playback unavailable in this browser.") : speech.speaking ? (hindi ? "बोल रहा है…" : "Speaking…") : speech.notice}</span>
          </div>
          {(!compact || inputFocused) && <p role="status" className={`mt-3 rounded-lg px-3 py-2 text-sm ${inputFocused ? "bg-emerald-50 text-emerald-900" : "bg-slate-50 text-slate-600"}`}>{inputFocused
            ? (hindi ? "लिखने के लिए तैयार — Wispr Flow का शॉर्टकट दबाएँ या टाइप करें।" : "Text field ready — use your Wispr Flow shortcut or type. The site is not recording audio.")
            : (hindi ? "बोलकर लिखने के लिए संदेश बॉक्स चुनें।" : "Focus the message box to dictate with Wispr Flow.")}</p>}
        </div>
        <form onSubmit={event => sendMessage(event)} className={`flex items-end gap-2 ${compact ? "p-3" : "p-4"}`}>
          <div className="min-w-0 flex-1"><label htmlFor="assistant-message" className="mb-1 block text-sm font-semibold">{hindi ? "आपका संदेश" : "Your message"}</label><textarea ref={inputRef} id="assistant-message" value={text} onChange={event => setText(event.target.value)} onFocus={() => setInputFocused(true)} onBlur={() => setInputFocused(false)} onKeyDown={event => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); sendMessage(); } }} disabled={busy} maxLength={2000} rows={compact ? 2 : 3} placeholder={detail?.pending ? (hindi ? "मंज़ूर करें, रद्द करें या मात्रा बदलें…" : "Confirm, cancel, or change the quantity…") : (hindi ? "यहाँ बोलकर या टाइप करके लिखें…" : "Dictate with Wispr Flow or type here…")} aria-describedby="voice-review-hint" className={`${compact ? "min-h-16" : "min-h-24"} w-full resize-y text-base ${field}`} /><p id="voice-review-hint" className="mt-1 text-xs text-slate-600">{hindi ? "भेजने से पहले लिखे हुए शब्द और राशि जाँचें। Ctrl+Enter से भेजें।" : "Review the text and amounts before sending. Press Ctrl+Enter to send."}</p></div>
          <button type="submit" disabled={busy || !text.trim()} className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-[#065f46] text-white disabled:opacity-50" aria-label={hindi ? "संदेश भेजें" : "Send message"}><Send size={19} /></button>
        </form>
      </section>
    </main>
  </div>;
}
