import { type LucideIcon } from "lucide-react";

/** Page heading inside the persistent shop dashboard shell. */
export function ShopPageHeader({ title, subtitle, icon: Icon }: {
  shopId: string; title: string; subtitle: string; icon: LucideIcon;
  active: "assistant" | "forecasts" | "planner" | "notifications"; hindi?: boolean;
}) {
  return <header className="mx-auto max-w-7xl px-4 pt-6 md:px-6 md:pt-8">
    <div className="flex min-w-0 items-center gap-3">
      <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-[#065f46] text-white"><Icon size={21} /></span>
      <div className="min-w-0"><p className="dm-eyebrow truncate">{subtitle}</p><h1 className="mt-0.5 truncate text-2xl font-extrabold tracking-tight sm:text-3xl">{title}</h1></div>
    </div>
  </header>;
}
