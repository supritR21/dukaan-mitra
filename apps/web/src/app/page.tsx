import { ArrowRight, BarChart3, Boxes, MessageCircleMore, ShieldCheck, Store } from "lucide-react";
import { getBackendReadiness } from "@/lib/backend";
import Link from "next/link";

const features = [
  { icon: MessageCircleMore, title: "Speak your way", text: "A voice-friendly workspace for Hindi, English and Hinglish." },
  { icon: Boxes, title: "Know your stock", text: "Track what is available, running low and nearing expiry." },
  { icon: BarChart3, title: "Plan with confidence", text: "Turn shop records into clear decisions about what to buy next." },
];

export default async function Home() {
  const readiness = await getBackendReadiness();
  const ready = readiness.status === "ready";
  return (
    <main className="min-h-screen">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-6">
        <div className="flex items-center gap-2 text-xl font-bold text-teal-900"><Store size={26} aria-hidden="true" />DukaanMitra</div>
        <span className="rounded-full border border-teal-200 bg-white px-3 py-1 text-sm text-teal-900">Built for Bharat&apos;s shops</span>
      </header>
      <section className="mx-auto grid max-w-6xl gap-12 px-6 pb-20 pt-16 md:grid-cols-2 md:items-center md:pt-24">
        <div>
          <p className="mb-5 text-sm font-bold uppercase tracking-[0.2em] text-teal-700">Your shop. Your language.</p>
          <h1 className="max-w-xl text-5xl font-bold leading-tight tracking-tight text-slate-900 md:text-6xl">A smarter partner for every shopkeeper.</h1>
          <p className="mt-6 max-w-lg text-lg leading-8 text-slate-600">Speak naturally. Manage effortlessly. Grow intelligently. DukaanMitra is being built to help local retailers understand their business and decide what to do next.</p>
          <div className="mt-8 flex flex-wrap items-center gap-4">
            <Link className="inline-flex items-center gap-2 rounded-xl bg-teal-800 px-6 py-3 font-semibold text-white hover:bg-teal-900" href="/register">Get started <ArrowRight size={18} aria-hidden="true" /></Link>
            <Link className="text-sm font-semibold text-teal-800" href="/login">Sign in</Link>
            <Link className="text-sm font-semibold text-teal-800" href="/voice/setup">Set up voice input</Link>
          </div>
        </div>
        <div className="rounded-3xl border border-teal-100 bg-white p-6 shadow-xl shadow-teal-900/5 md:p-8" id="foundation">
          <div className="flex items-center justify-between border-b border-slate-100 pb-5">
            <div><p className="text-sm text-slate-500">Application foundation</p><h2 className="mt-1 text-2xl font-bold">System status</h2></div>
            <ShieldCheck className="text-teal-700" size={30} aria-hidden="true" />
          </div>
          <div className="mt-6 flex items-center justify-between rounded-xl bg-slate-50 p-4">
            <span className="font-medium">Backend, database &amp; Redis</span>
            <span className={`rounded-full px-3 py-1 text-sm font-semibold ${ready ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-900"}`} role="status">{ready ? "Connected" : "Unavailable"}</span>
          </div>
          <p className="mt-6 text-sm leading-6 text-slate-500">This page checks the real backend readiness endpoint. Business workflows arrive in the following phases.</p>
        </div>
      </section>
      <section className="border-t border-teal-100 bg-white py-16">
        <div className="mx-auto grid max-w-6xl gap-6 px-6 md:grid-cols-3">
          {features.map(({ icon: Icon, title, text }) => <article key={title} className="rounded-2xl border border-slate-100 p-6"><Icon className="text-teal-700" size={28} aria-hidden="true" /><h3 className="mt-5 text-lg font-bold">{title}</h3><p className="mt-2 leading-7 text-slate-600">{text}</p></article>)}
        </div>
      </section>
    </main>
  );
}
