import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { auth } from "@/lib/auth";
import { BusinessQueryProvider } from "@/components/business-query-provider";
import { FloatingAssistant } from "@/components/floating-assistant";

export default async function ShopLayout({ children, params }: Readonly<{
  children: React.ReactNode;
  params: Promise<{ shopId: string }>;
}>) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) redirect("/login");
  const { shopId } = await params;
  return <BusinessQueryProvider>{children}<FloatingAssistant shopId={shopId} /></BusinessQueryProvider>;
}
