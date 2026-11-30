"use client";

import { createContext, useContext, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  BarChart3, Bell, Boxes, Calculator, ChevronLeft, ChevronRight, CreditCard,
  LayoutDashboard, Menu, MessageCircle, Package, ReceiptText, Search, Settings, ShoppingCart,
  Store, TrendingUp, Truck, Users, X, type LucideIcon,
} from "lucide-react";
import { businessApi, type Shop } from "@/lib/api-client";
import { translate, type BusinessLanguage } from "@/lib/business-i18n";

type NavItem = { label: string; href: string; icon: LucideIcon };
type NavGroup = { title: string; links: NavItem[] };
const LanguageContext = createContext<BusinessLanguage>("en");
export const useDashboardLanguage = () => useContext(LanguageContext);

function groups(root: string): NavGroup[] {
  return [
    { title: "Workspace", links: [
      { label: "Overview", href: `${root}/operations`, icon: LayoutDashboard },
      { label: "Business assistant", href: `${root}/assistant`, icon: MessageCircle },
    ] },
    { title: "Business management", links: [
      { label: "Sales", href: `${root}/operations/sales`, icon: ReceiptText },
      { label: "Inventory", href: `${root}/operations/inventory`, icon: Boxes },
      { label: "Products", href: `${root}/operations/products`, icon: Package },
      { label: "Customers & Udhaar", href: `${root}/operations/credit`, icon: Users },
      { label: "Expenses", href: `${root}/operations/expenses`, icon: CreditCard },
      { label: "Suppliers", href: `${root}/operations/suppliers`, icon: Truck },
      { label: "Purchases", href: `${root}/operations/purchases`, icon: ShoppingCart },
    ] },
    { title: "Business intelligence", links: [
      { label: "Reports", href: `${root}/operations/reports`, icon: BarChart3 },
      { label: "Demand forecasts", href: `${root}/forecasts`, icon: TrendingUp },
      { label: "Purchase planner", href: `${root}/planner`, icon: Calculator },
    ] },
    { title: "Shop", links: [
      { label: "Notifications", href: `${root}/notifications`, icon: Bell },
      { label: "Shop access", href: root, icon: Store },
      { label: "Settings", href: `${root}/settings`, icon: Settings },
    ] },
  ];
}

export function DashboardShell({ shopId, userName, userEmail, initialCollapsed, children }: {
  shopId: string; userName: string; userEmail: string; initialCollapsed: boolean; children: React.ReactNode;
}) {
  const root = `/shops/${shopId}`;
  const pathname = usePathname();
  const shop = useQuery({ queryKey: ["business", shopId, "shop"], queryFn: () => businessApi<Shop>(root) });
  const [collapsed, setCollapsed] = useState(initialCollapsed);
  const [drawer, setDrawer] = useState<{ path: string; open: boolean }>({ path: "", open: false });
  const [navSearch, setNavSearch] = useState("");
  const [pageSearch, setPageSearch] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [chosenLanguage, setChosenLanguage] = useState<BusinessLanguage | null>(null);
  const closeDrawer = useRef<HTMLButtonElement>(null);
  const drawerPane = useRef<HTMLElement>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const scrollPositions = useRef(new Map<string, number>());
  const mobileOpen = drawer.open && drawer.path === pathname;
  const language = chosenLanguage ?? (shop.data?.preferred_language === "hi" ? "hi" : "en");
  const t = (label: string) => translate(language, label);
  const navigation = groups(root);
  const allLinks = navigation.flatMap(group => group.links);
  const active = allLinks.find(item => item.href === pathname);
  const pageTitle = active?.label ?? "Overview";
  const shopName = shop.data?.name ?? "Your shop";
  const compactLabels = collapsed ? "hidden" : "hidden lg:block";

  useEffect(() => {
    Promise.resolve().then(() => {
      const saved = window.localStorage.getItem(`dukaan-language-${shopId}`);
      if (saved === "en" || saved === "hi") setChosenLanguage(saved);
    });
  }, [shopId]);
  useEffect(() => {
    const onLanguage = (event: Event) => {
      const next = (event as CustomEvent<BusinessLanguage>).detail;
      if (next === "en" || next === "hi") {
        setChosenLanguage(next);
        window.localStorage.setItem(`dukaan-language-${shopId}`, next);
        document.documentElement.lang = next;
      }
    };
    window.addEventListener("dukaan:language-change", onLanguage);
    return () => window.removeEventListener("dukaan:language-change", onLanguage);
  }, [shopId]);
  useEffect(() => {
    if (!mobileOpen) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeDrawer.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setDrawer({ path: "", open: false });
      if (event.key === "Tab" && drawerPane.current) {
        const focusable = Array.from(drawerPane.current.querySelectorAll<HTMLElement>('a[href], button:not([disabled])'));
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => { document.body.style.overflow = previous; document.removeEventListener("keydown", onKey); };
  }, [mobileOpen]);
  useEffect(() => { if (searchOpen) searchInput.current?.focus(); }, [searchOpen]);
  useEffect(() => {
    const pane = content.current;
    if (!pane) return;
    const positions = scrollPositions.current;
    pane.scrollTop = positions.get(pathname) ?? 0;
    return () => { positions.set(pathname, pane.scrollTop); };
  }, [pathname]);

  function toggleSidebar() {
    setNavSearch("");
    const next = !collapsed;
    setCollapsed(next);
    document.cookie = `dukaan-sidebar-collapsed=${next}; Path=/; Max-Age=31536000; SameSite=Lax`;
  }
  function changeLanguage(next: BusinessLanguage) {
    setChosenLanguage(next);
    window.localStorage.setItem(`dukaan-language-${shopId}`, next);
    document.documentElement.lang = next;
  }
  function navLinks(isMobile: boolean) {
    return navigation.map(group => {
      const links = group.links.filter(item => isMobile || t(item.label).toLocaleLowerCase().includes(navSearch.toLocaleLowerCase()));
      if (!links.length) return null;
      return <div key={group.title} className="space-y-1">
        <p className={`px-3 text-[10px] font-extrabold uppercase tracking-[.13em] text-[#64748b] ${isMobile ? "" : compactLabels}`}>{group.title}</p>
        {links.map(item => {
          const Icon = item.icon;
          const current = item.href === pathname;
          return <Link key={item.href} href={item.href} title={t(item.label)} aria-label={t(item.label)} aria-current={current ? "page" : undefined}
            onClick={isMobile ? () => setDrawer({ path: "", open: false }) : undefined}
            className={`flex min-h-11 items-center gap-3 rounded-xl px-3 py-2 text-xs font-semibold transition-colors ${current ? "bg-[#e9f7ef] text-[#065f46]" : "text-[#52615b] hover:bg-[#f3f8f4] hover:text-[#065f46]"} ${isMobile ? "" : "justify-center lg:justify-start"} ${collapsed && !isMobile ? "lg:justify-center" : ""}`}>
            <Icon size={18} className="shrink-0" aria-hidden="true" />
            <span className={isMobile ? "" : compactLabels}>{t(item.label)}</span>
          </Link>;
        })}
      </div>;
    });
  }

  return <LanguageContext.Provider value={language}>
    <div className={`mx-auto min-h-dvh max-w-[1600px] transition-[grid-template-columns] duration-200 ease-out md:grid md:h-dvh md:min-h-0 md:grid-cols-[76px_minmax(0,1fr)] md:overflow-hidden ${collapsed ? "lg:grid-cols-[76px_minmax(0,1fr)]" : "lg:grid-cols-[260px_minmax(0,1fr)]"}`}>
      <aside aria-label="Shop navigation" className="business-scroll hidden min-h-0 flex-col overflow-y-auto overscroll-contain border-r border-[#e2e8e4] bg-white px-3 py-5 md:flex">
        <div className={`flex items-center gap-2 px-1 ${collapsed ? "lg:flex-col" : "lg:justify-between"}`}>
          <Link href="/shops" title="DukaanMitra" aria-label="Switch shop" className="flex items-center gap-2 overflow-hidden font-extrabold tracking-tight text-[#065f46]"><span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-[#065f46] text-white"><Store size={19} /></span><span className={compactLabels}>DukaanMitra</span></Link>
          <button type="button" onClick={toggleSidebar} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"} className="hidden rounded-lg p-2 text-[#64748b] hover:bg-[#f0f7f1] lg:block">{collapsed ? <ChevronRight size={17} /> : <ChevronLeft size={17} />}</button>
        </div>
        <Link href="/shops" title={shopName} aria-label={`Switch shop from ${shopName}`} className={`mt-6 flex min-h-12 items-center gap-3 rounded-xl border border-[#e2e8e4] p-2 hover:bg-[#f8faf7] ${collapsed ? "lg:justify-center" : ""}`}><span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-[#eaf7ef] font-bold text-[#065f46]">{shopName.slice(0, 1).toUpperCase()}</span><span className={`min-w-0 flex-1 ${compactLabels}`}><strong className="block truncate text-xs">{shopName}</strong><span className="block truncate text-[11px] text-[#64748b]">{shop.data?.location || t("Switch shop")}</span></span></Link>
        <label className={`mt-5 items-center gap-2 rounded-xl border border-[#e2e8e4] bg-[#f8faf7] px-3 text-[#64748b] ${collapsed ? "hidden" : "hidden lg:flex"}`}><Search size={16} /><input aria-label="Find navigation page" value={navSearch} onChange={event => setNavSearch(event.target.value)} placeholder="Find a page…" className="min-w-0 w-full bg-transparent py-2.5 text-xs outline-none" /></label>
        <nav aria-label="Business sections" className="mt-5 space-y-5">{navLinks(false)}</nav>
      </aside>

      <div ref={content} aria-label="Business content" className="business-scroll min-w-0 max-w-full overflow-x-hidden md:min-h-0 md:overflow-y-auto md:overscroll-contain">
        <header className="sticky top-0 z-40 flex min-h-16 items-center justify-between gap-3 border-b border-[#e2e8e4] bg-white/95 px-4 py-3 backdrop-blur-sm md:px-7">
          <div className="flex min-w-0 items-center gap-3">
            <button type="button" onClick={() => setDrawer({ path: pathname, open: true })} aria-label="Open navigation" aria-expanded={mobileOpen} className="rounded-lg p-2 text-[#065f46] hover:bg-[#eaf7ef] md:hidden"><Menu size={21} /></button>
            <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-xs text-[#64748b]"><Link href="/shops" className="hidden hover:text-[#065f46] sm:block">Shops</Link><ChevronRight size={14} className="hidden shrink-0 sm:block" /><span className="hidden max-w-28 truncate sm:block sm:max-w-48">{shopName}</span><ChevronRight size={14} className="hidden shrink-0 sm:block" /><strong className="truncate text-[#172b24]">{t(pageTitle)}</strong></nav>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <button type="button" onClick={() => setSearchOpen(true)} aria-label="Search pages" className="rounded-lg border border-[#e2e8e4] p-2 text-[#52615b] hover:bg-[#f8faf7]"><Search size={17} /></button>
            <label htmlFor="dashboard-language" className="sr-only">Language</label><select id="dashboard-language" value={language} onChange={event => changeLanguage(event.target.value as BusinessLanguage)} className="rounded-lg border border-[#e2e8e4] bg-white px-2 py-2 text-xs font-semibold"><option value="en">English</option><option value="hi">हिन्दी</option></select>
            <Link href={`${root}/notifications`} title="Notifications" aria-label="Notifications" className="hidden rounded-lg border border-[#e2e8e4] p-2 text-[#52615b] hover:bg-[#f8faf7] sm:inline-flex"><Bell size={17} /></Link>
            <details className="relative"><summary aria-label="User profile" title={userName} className="flex size-9 list-none items-center justify-center rounded-full bg-[#eaf7ef] text-xs font-extrabold text-[#065f46] [&::-webkit-details-marker]:hidden">{userName.slice(0, 1).toUpperCase()}</summary><div className="absolute right-0 top-12 z-50 w-60 rounded-xl border border-[#e2e8e4] bg-white p-3 text-sm shadow-xl"><strong className="block truncate">{userName}</strong><span className="block truncate text-xs text-[#64748b]">{userEmail}</span><Link href={root} className="mt-3 block rounded-lg px-2 py-2 text-[#065f46] hover:bg-[#eaf7ef]">Shop access</Link><Link href="/shops" className="block rounded-lg px-2 py-2 text-[#065f46] hover:bg-[#eaf7ef]">Switch shop</Link></div></details>
          </div>
        </header>
        <div className="min-w-0">{children}</div>
      </div>
    </div>

    {mobileOpen && <div className="fixed inset-0 z-[80] md:hidden"><button type="button" aria-label="Close navigation" onClick={() => setDrawer({ path: "", open: false })} className="absolute inset-0 bg-[#172b24]/50" /><aside ref={drawerPane} role="dialog" aria-modal="true" aria-label="Shop navigation" className="business-scroll absolute inset-y-0 left-0 w-[min(320px,85vw)] overflow-y-auto bg-white px-4 py-5 shadow-2xl"><div className="flex items-center justify-between"><span className="flex items-center gap-2 font-extrabold text-[#065f46]"><Store size={21} />DukaanMitra</span><button ref={closeDrawer} type="button" onClick={() => setDrawer({ path: "", open: false })} aria-label="Close navigation" className="rounded-lg p-2 text-[#52615b] hover:bg-[#eaf7ef]"><X size={20} /></button></div><Link href="/shops" className="mt-5 block rounded-xl border border-[#e2e8e4] p-3 font-semibold text-[#065f46]">{shopName} · {t("Switch shop")}</Link><nav aria-label="Mobile business sections" className="mt-5 space-y-5">{navLinks(true)}</nav></aside></div>}

    {searchOpen && <div className="fixed inset-0 z-[90] flex items-start justify-center bg-[#172b24]/45 px-4 pt-[12dvh]" onMouseDown={event => { if (event.target === event.currentTarget) setSearchOpen(false); }}><div role="dialog" aria-modal="true" aria-label="Find a shop page" onKeyDown={event => { if (event.key === "Escape") setSearchOpen(false); }} className="dm-card w-full max-w-lg overflow-hidden shadow-2xl"><div className="flex items-center gap-3 border-b border-[#e2e8e4] p-4"><Search size={19} className="text-[#065f46]" /><input ref={searchInput} aria-label="Find a shop page" value={pageSearch} onChange={event => setPageSearch(event.target.value)} placeholder="Search pages…" className="min-w-0 flex-1 bg-transparent text-sm outline-none" /><button type="button" onClick={() => setSearchOpen(false)} aria-label="Close search" className="rounded-lg p-2 hover:bg-[#f3f8f4]"><X size={18} /></button></div><nav aria-label="Search results" className="business-scroll max-h-[55dvh] overflow-y-auto p-2">{allLinks.filter(item => t(item.label).toLocaleLowerCase().includes(pageSearch.toLocaleLowerCase())).map(item => <Link key={item.href} href={item.href} onClick={() => setSearchOpen(false)} className="flex items-center justify-between rounded-lg px-3 py-3 text-sm font-semibold hover:bg-[#eaf7ef] hover:text-[#065f46]">{t(item.label)}<ChevronRight size={15} /></Link>)}{!allLinks.some(item => t(item.label).toLocaleLowerCase().includes(pageSearch.toLocaleLowerCase())) && <p className="p-4 text-sm text-[#64748b]">No matching pages.</p>}</nav></div></div>}
  </LanguageContext.Provider>;
}
