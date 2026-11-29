import Link from "next/link";
import { ArrowLeft, Bell, Calculator, ChevronRight, LayoutDashboard, MessageCircleMore, Store, TrendingUp, type LucideIcon } from "lucide-react";
import { translate } from "@/lib/business-i18n";

export function ShopPageHeader({ shopId, title, subtitle, icon: Icon, active, hindi = false }: {
  shopId: string; title: string; subtitle: string; icon: LucideIcon;
  active: "assistant" | "forecasts" | "planner" | "notifications"; hindi?: boolean;
}) {
  const root = `/shops/${shopId}`;
  const links = [
    { id: "overview", label: "Overview", icon: LayoutDashboard, href: `${root}/operations` },
    { id: "assistant", label: "Business assistant", icon: MessageCircleMore, href: `${root}/assistant` },
    { id: "forecasts", label: "Demand forecasts", icon: TrendingUp, href: `${root}/forecasts` },
    { id: "planner", label: "Smart Purchase Planner", icon: Calculator, href: `${root}/planner` },
    { id: "notifications", label: "Notifications", icon: Bell, href: `${root}/notifications` },
  ];
  return <header className="border-b border-[#e2e8e4] bg-white">
    <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-4 md:px-6">
      <div className="flex min-w-0 items-center gap-3"><Link href={`${root}/operations`} className="rounded-lg p-2 text-[#64748b] hover:bg-[#eaf7ef] hover:text-[#065f46]" aria-label={hindi ? "ओवरव्यू पर वापस जाएँ" : "Back to overview"}><ArrowLeft size={19} /></Link><span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-[#065f46] text-white"><Icon size={20} /></span><div className="min-w-0"><p className="text-[11px] font-semibold text-[#64748b]"><Link href="/shops" className="hover:text-[#065f46]">DukaanMitra</Link> <ChevronRight size={11} className="inline" /> {subtitle}</p><h1 className="truncate text-lg font-extrabold tracking-tight md:text-xl">{title}</h1></div></div>
      <Link href="/shops" className="hidden items-center gap-2 rounded-xl border border-[#e2e8e4] px-3 py-2 text-xs font-bold text-[#065f46] hover:bg-[#f8faf7] sm:inline-flex"><Store size={15} /> {translate(hindi ? "hi" : "en", "Switch shop")}</Link>
    </div>
    <nav aria-label={hindi ? "दुकान के पेज" : "Shop pages"} className="business-scroll mx-auto flex max-w-7xl gap-1 overflow-x-auto px-4 pb-3 md:px-6">{links.map(item => { const NavIcon = item.icon; return <Link key={item.id} href={item.href} aria-current={active === item.id ? "page" : undefined} className={`inline-flex shrink-0 items-center gap-2 rounded-lg px-3 py-2 text-xs font-bold transition-colors ${active === item.id ? "bg-[#eaf7ef] text-[#065f46]" : "text-[#64748b] hover:bg-[#f8faf7] hover:text-[#065f46]"}`}><NavIcon size={15} />{translate(hindi ? "hi" : "en", item.label)}</Link>; })}</nav>
  </header>;
}
