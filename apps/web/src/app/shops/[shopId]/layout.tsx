import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";
import { auth } from "@/lib/auth";
import { BusinessQueryProvider } from "@/components/business-query-provider";
import { DashboardShell } from "@/components/dashboard-shell";
import { FloatingAssistant } from "@/components/floating-assistant";

export default async function ShopLayout({ children, params }: Readonly<{
  children: React.ReactNode;
  params: Promise<{ shopId: string }>;
}>) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) redirect("/login");
  const { shopId } = await params;
  const initialCollapsed = (await cookies()).get("dukaan-sidebar-collapsed")?.value === "true";
  return <BusinessQueryProvider><DashboardShell shopId={shopId}
    userName={session.user.name || session.user.email} userEmail={session.user.email}
    initialCollapsed={initialCollapsed}>
    {children}<FloatingAssistant shopId={shopId} />
  </DashboardShell></BusinessQueryProvider>;
}
