import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { auth } from "@/lib/auth";
import { BusinessQueryProvider } from "@/components/business-query-provider";
import { ForecastWorkspace } from "@/components/forecast-workspace";

export default async function ForecastPage({ params }: { params: Promise<{ shopId: string }> }) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) redirect("/login");
  const { shopId } = await params;
  return <BusinessQueryProvider><ForecastWorkspace shopId={shopId} /></BusinessQueryProvider>;
}
