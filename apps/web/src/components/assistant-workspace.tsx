"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Check, CircleHelp, Maximize2, MessageCircle, Plus, RotateCcw, Send, Square, Volume2, VolumeX, X } from "lucide-react";
import { businessApi, businessStream, type Shop } from "@/lib/api-client";
import { useAssistantSpeech } from "@/lib/use-assistant-speech";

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
  "मैंने आज कितनी बिक्री की?",
];
const field = "rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900";

function CardView({ card }: { card: Card }) {
  const data = card.data;
  const rows = (data.products ?? data.customers ?? data.quotes) as Record<string, unknown>[] | undefined;
  const trend = data.daily_trend as { date: string; revenue: string }[] | undefined;
  const forecasts = data.forecasts as { product_name: string; expected_demand: string | null; unit: string; data_sufficiency: string }[] | undefined;
  const planItems = data.items as { product_name: string; quantity: string; unit: string; investment: string }[] | undefined;
  return <div className="mt-3 rounded-xl border border-teal-100 bg-teal-50 p-3 text-sm">
    <p className="font-semibold text-teal-950">{card.label}</p>
    {data.revenue !== undefined && <div className="mt-2 flex flex-wrap gap-3 text-slate-700"><span>Sales: ₹{String(data.revenue)}</span><span>Gross profit: ₹{String(data.gross_profit)}</span><span>Transactions: {String(data.sales_count)}</span></div>}
    {data.outstanding !== undefined && <p className="mt-2">{String(data.customer_name)}: ₹{String(data.outstanding)}</p>}
    {rows && <div className="mt-2 space-y-1">{rows.length ? rows.slice(0, 12).map((row, i) => <p key={i} className="flex justify-between gap-3 border-t border-teal-100 pt-1"><span>{String(row.name ?? row.customer_name ?? row.supplier ?? "Item")}</span><span>{card.kind === "top_product" ? `₹${row.gross_profit} gross profit` : row.quantity !== undefined ? `${row.quantity} ${row.unit ?? ""}` : row.price !== undefined ? `₹${row.price}` : row.outstanding !== undefined ? `₹${row.outstanding}` : ""}</span></p>) : <p>No matching records.</p>}</div>}
    {forecasts && <div className="mt-2 space-y-1">{forecasts.slice(0, 8).map(row => <p key={row.product_name} className="flex justify-between gap-2 border-t border-teal-100 pt-1"><span>{row.product_name}</span><span>{row.expected_demand === null ? "Insufficient history" : `${row.expected_demand} ${row.unit} · ${row.data_sufficiency}`}</span></p>)}</div>}
    {planItems && <div className="mt-2 space-y-1"><p>Investment: ₹{String(data.total_investment)} / ₹{String(data.budget)} · Expected incremental profit: ₹{String(data.expected_incremental_profit)}</p>{planItems.slice(0, 8).map(row => <p key={row.product_name} className="flex justify-between gap-2 border-t border-teal-100 pt-1"><span>{row.product_name}</span><span>{row.quantity} {row.unit} · ₹{row.investment}</span></p>)}{typeof data.shop_id === "string" && <Link href={`/shops/${data.shop_id}/planner`} className="mt-2 inline-block font-semibold text-teal-800 underline">Review saved plan</Link>}</div>}
    {trend && trend.length > 0 && <div className="mt-3 flex h-16 items-end gap-1" aria-label="Daily sales trend">{trend.slice(-14).map((day, i) => {
      const max = Math.max(1, ...trend.map(item => Number(item.revenue)));
      return <div key={`${day.date}-${i}`} title={`${day.date}: ₹${day.revenue}`} className="min-w-2 flex-1 rounded-t bg-teal-600" style={{ height: `${Math.max(4, Number(day.revenue) / max * 100)}%` }} />;
    })}</div>}
  </div>;
}

export function AssistantWorkspace({ shopId, compact = false, onClose }: { shopId: string; compact?: boolean; onClose?: () => void }) {
  const root = `/shops/${shopId}`;
  const apiRoot = `${root}/assistant`;
  const [shop, setShop] = useState<Shop | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [streaming, setStreaming] = useState("");
  const [error, setError] = useState("");
  const [edits, setEdits] = useState<Record<number, Edit>>({});
  const [inputFocused, setInputFocused] = useState(false);
  const messagesRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const speech = useAssistantSpeech();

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
    if (!message || busy || detail?.pending) return;
    speech.stop();
    setBusy(true); setError(""); setStreaming(""); setText("");
    try {
      let id = selected;
      if (!id) {
        const row = await businessApi<Conversation>(`${apiRoot}/conversations`, { method: "POST", body: JSON.stringify({}) });
        id = row.id; setSelected(id); setConversations(items => [row, ...items]);
      }
      setDetail(current => current ? { ...current, messages: [...current.messages, { id: crypto.randomUUID(), role: "user", content: message, cards: [] }] } : current);
      let spokenText = "";
      let spokenLanguage = "";
      await businessStream(`${apiRoot}/conversations/${id}/messages/stream`, { request_id: crypto.randomUUID(), text: message }, (name, payload) => {
        if (name === "delta") setStreaming(value => value + String(payload.text ?? ""));
        if (name === "error") throw new Error(String(payload.detail ?? "Assistant request failed"));
        if (name === "done") { spokenText = String(payload.text ?? ""); spokenLanguage = String(payload.language ?? ""); }
      });
      await refresh(id);
      setStreaming("");
      if (spokenText) speech.speak(spokenText, spokenLanguage);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
      setText(message);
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
      const response = await businessApi<{ text: string; language?: string }>(`${apiRoot}/conversations/${selected}/requests/${detail.pending.request_id}/resume`, {
        method: "POST", body: JSON.stringify({ decision, edits: decision === "approve" ? Object.values(edits).filter(item => Object.keys(item).length > 1) : [] }),
      });
      setEdits({}); await refresh(selected);
      speech.speak(response.text, response.language);
    } catch (exc) { setError(exc instanceof Error ? exc.message : String(exc)); }
    finally { setBusy(false); }
  }

  const hindi = shop?.preferred_language === "hi";
  return <div className={compact ? "flex h-full min-h-0 flex-col bg-[#f8f8f3] text-slate-900" : "min-h-screen bg-[#f8f8f3] text-slate-900"}>
    <header className={`border-b border-teal-100 bg-white ${compact ? "px-3 py-2" : "px-4 py-4"}`}><div className="mx-auto flex max-w-7xl items-center gap-3">{!compact && <Link href={`${root}/operations`} className="rounded-lg p-2 hover:bg-teal-50" aria-label="Back to business"><ArrowLeft size={20} /></Link>}<div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-teal-800 text-white"><MessageCircle size={21} /></div><div className="min-w-0 flex-1"><h1 className={`${compact ? "text-base" : "text-xl"} font-bold`}>{hindi ? "व्यापार सहायक" : "Business assistant"}</h1><p className="truncate text-xs text-slate-500">{shop?.name ?? "DukaanMitra"} · Hindi, English, Hinglish</p></div>{compact ? <><Link href={`${root}/assistant`} onClick={onClose} className="rounded-lg p-2 text-teal-900 hover:bg-teal-50" aria-label="Open full assistant page"><Maximize2 size={18} /></Link><button type="button" onClick={onClose} className="rounded-lg p-2 text-slate-700 hover:bg-slate-100" aria-label="Close assistant"><X size={20} /></button></> : <Link href="/voice/setup" className="inline-flex items-center gap-1 rounded-xl border border-teal-200 px-3 py-2 text-sm font-semibold text-teal-900 hover:bg-teal-50"><CircleHelp size={16} />{hindi ? "बोलकर लिखने की मदद" : "Voice setup"}</Link>}</div></header>
    <main className={compact ? "flex min-h-0 flex-1 flex-col gap-2 p-2" : "mx-auto grid max-w-7xl gap-4 p-4 lg:grid-cols-[260px_minmax(0,1fr)]"}>
      {compact ? <div className="flex shrink-0 items-center gap-2"><button type="button" onClick={newConversation} className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-teal-800 text-white hover:bg-teal-900" aria-label="New conversation"><Plus size={19} /></button><select aria-label="Choose conversation" value={selected ?? ""} onChange={event => { if (event.target.value) void openConversation(event.target.value); else { setSelected(null); setDetail(null); } }} className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm"><option value="">New conversation</option>{conversations.map(item => <option key={item.id} value={item.id}>{item.title}{item.pending_request_id ? " · Awaiting approval" : ""}</option>)}</select><Link href="/voice/setup" className="rounded-lg border border-teal-200 p-2 text-teal-900" aria-label="Voice setup"><CircleHelp size={17} /></Link></div> : <aside className="rounded-2xl border border-slate-200 bg-white p-3 lg:min-h-[75vh]"><button onClick={newConversation} className="flex w-full items-center justify-center gap-2 rounded-xl bg-teal-800 px-4 py-3 font-semibold text-white hover:bg-teal-900"><Plus size={18} /> New conversation</button><h2 className="mt-5 px-2 text-xs font-bold uppercase tracking-wide text-slate-500">Conversations</h2><div className="mt-2 flex gap-2 overflow-x-auto lg:block lg:space-y-1">{conversations.map(item => <button key={item.id} onClick={() => openConversation(item.id)} className={`min-w-40 rounded-xl px-3 py-2 text-left text-sm lg:w-full ${selected === item.id ? "bg-teal-50 font-semibold text-teal-950" : "hover:bg-slate-50"}`}><span className="block truncate">{item.title}</span>{item.pending_request_id && <span className="text-xs text-amber-700">Awaiting approval</span>}</button>)}</div><div className="mt-5 rounded-xl bg-amber-50 p-3 text-sm text-amber-950"><p className="font-semibold">{hindi ? "बोलकर लिखें" : "Dictate with Wispr Flow"}</p><p className="mt-1">{hindi ? "नीचे संदेश बॉक्स चुनें, Flow का शॉर्टकट दबाएँ, फिर लिखे हुए शब्द जाँचें।" : "Focus the message box, use your Flow shortcut, then review the inserted words."}</p><Link href="/voice/setup" className="mt-2 inline-block font-semibold underline">{hindi ? "सेटअप देखें" : "Setup instructions"}</Link></div></aside>}
      <section className={compact ? "flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm" : "flex min-h-[75vh] flex-col rounded-2xl border border-slate-200 bg-white shadow-sm"}>
        <div className={`border-b border-slate-100 ${compact ? "px-3 py-2" : "px-5 py-4"}`}><h2 className="truncate font-bold">{detail?.title ?? (hindi ? "आज मैं कैसे मदद करूँ?" : "How can I help your shop today?")}</h2><p className="text-xs text-slate-500">Ask about sales, stock, credit, expenses, and suppliers.</p></div>
        <div ref={messagesRef} className={compact ? "min-h-0 flex-1 space-y-3 overflow-y-auto p-3" : "max-h-[62vh] min-h-[45vh] flex-1 space-y-4 overflow-y-auto p-4 md:p-6"} aria-live="polite">
          {!detail?.messages.length && (compact
            ? <div className="space-y-2"><p className="text-xs text-slate-600">{hindi ? "कोई सवाल पूछें या बिक्री दर्ज करें।" : "Ask a question or record a sale."}</p>{[hindi ? suggestions[4] : suggestions[0], suggestions[2], suggestions[3]].map(item => <button key={item} onClick={() => sendMessage(undefined, item)} className="block w-full rounded-xl border border-teal-200 bg-teal-50 px-3 py-2 text-left text-sm hover:bg-teal-100">{item}</button>)}</div>
            : <div className="mx-auto max-w-xl py-12 text-center"><div className="mx-auto flex size-14 items-center justify-center rounded-2xl bg-amber-100 text-amber-900"><MessageCircle size={28} /></div><h3 className="mt-4 text-xl font-bold">Talk to your business partner</h3><p className="mt-2 text-sm text-slate-500">Try a question or record a transaction. You will review every change before it is saved.</p><div className="mt-6 grid gap-2 sm:grid-cols-2">{suggestions.map(item => <button key={item} onClick={() => sendMessage(undefined, item)} className="rounded-xl border border-teal-200 bg-teal-50 p-3 text-left text-sm hover:bg-teal-100">{item}</button>)}</div></div>)}
          {detail?.messages.map(message => <div key={message.id} className={`max-w-[90%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${message.role === "user" ? "ml-auto bg-teal-800 text-white" : "bg-slate-100"}`}><p className="whitespace-pre-wrap">{message.content}</p>{message.cards?.map((card, index) => <CardView key={index} card={card} />)}{message.role === "assistant" && speech.supported && <button type="button" onClick={() => speech.speak(message.content, undefined, true)} className="mt-2 inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-semibold text-teal-900 hover:bg-teal-100" aria-label="Read this response aloud"><Volume2 size={14} />{hindi ? "सुनें" : "Listen"}</button>}</div>)}
          {busy && streaming && <div className="max-w-[90%] rounded-2xl bg-slate-100 px-4 py-3 text-sm">{streaming}</div>}
          {busy && !streaming && <p className="text-sm text-slate-500">Working…</p>}
          {detail?.pending && <div className="rounded-2xl border-2 border-amber-300 bg-amber-50 p-4">
            <h3 className="font-bold text-amber-950">Review before recording</h3>
            <p className="mt-1 text-sm text-amber-900">{detail.pending.text}</p>
            <div className="mt-3 space-y-3">{detail.pending.steps.map(step => <div key={step.index} className="rounded-xl border border-amber-200 bg-white p-3">
              <p className="font-semibold">{step.label}</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {step.kind !== "stock_receipt" && <label className="text-xs text-slate-600">Amount (₹)<input aria-label={`Amount for step ${step.index + 1}`} type="number" min="0.01" step="0.01" defaultValue={step.total ?? String(step.data.amount ?? "")} onChange={event => updateEdit(step.index, "amount", event.target.value)} className={`mt-1 block w-28 ${field}`} /></label>}
                {(step.kind === "sale" || step.kind === "stock_receipt") && step.items?.length === 1 && <label className="text-xs text-slate-600">Quantity<input aria-label={`Quantity for step ${step.index + 1}`} type="number" min="0.001" step="0.001" defaultValue={step.items[0].quantity} onChange={event => updateEdit(step.index, "quantity", event.target.value)} className={`mt-1 block w-28 ${field}`} /></label>}
                {["sale", "credit_repayment", "supplier_payment"].includes(step.kind) && <label className="text-xs text-slate-600">Payment<select aria-label={`Payment for step ${step.index + 1}`} defaultValue="" onChange={event => updateEdit(step.index, "payment_method", event.target.value)} className={`mt-1 block ${field}`}><option value="">Keep proposed</option><option value="cash">Cash</option><option value="upi">UPI</option>{step.kind === "sale" && <option value="credit">Credit</option>}</select></label>}
              </div>
            </div>)}</div>
            <div className="mt-4 flex flex-wrap gap-2"><button disabled={busy} onClick={() => decide("approve")} className="flex items-center gap-2 rounded-xl bg-teal-800 px-4 py-2 font-semibold text-white disabled:opacity-50"><Check size={17} /> Approve</button><button disabled={busy} onClick={() => decide("reject")} className="flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-2 font-semibold disabled:opacity-50"><X size={17} /> Reject</button></div>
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
          <div className="min-w-0 flex-1"><label htmlFor="assistant-message" className="mb-1 block text-sm font-semibold">{hindi ? "आपका संदेश" : "Your message"}</label><textarea ref={inputRef} id="assistant-message" value={text} onChange={event => setText(event.target.value)} onFocus={() => setInputFocused(true)} onBlur={() => setInputFocused(false)} onKeyDown={event => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); sendMessage(); } }} disabled={busy || !!detail?.pending} maxLength={2000} rows={compact ? 2 : 3} placeholder={detail?.pending ? "Approve or reject the proposed changes" : (hindi ? "यहाँ बोलकर या टाइप करके लिखें…" : "Dictate with Wispr Flow or type here…")} aria-describedby="voice-review-hint" className={`${compact ? "min-h-16" : "min-h-24"} w-full resize-y text-base ${field}`} /><p id="voice-review-hint" className="mt-1 text-xs text-slate-600">{hindi ? "भेजने से पहले लिखे हुए शब्द और राशि जाँचें। Ctrl+Enter से भेजें।" : "Review the text and amounts before sending. Press Ctrl+Enter to send."}</p></div>
          <button type="submit" disabled={busy || !text.trim() || !!detail?.pending} className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-teal-800 text-white disabled:opacity-50" aria-label="Send message"><Send size={19} /></button>
        </form>
      </section>
    </main>
  </div>;
}
