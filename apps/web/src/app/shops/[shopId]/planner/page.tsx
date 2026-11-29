import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { auth } from "@/lib/auth";
import { BusinessQueryProvider } from "@/components/business-query-provider";
import { PlannerWorkspace } from "@/components/planner-workspace";

export default async function PlannerPage({ params }: { params: Promise<{ shopId: string }> }) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) redirect("/login");
  const { shopId } = await params;
  return <BusinessQueryProvider><PlannerWorkspace shopId={shopId} /></BusinessQueryProvider>;
}
