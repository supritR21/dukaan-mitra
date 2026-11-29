import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { auth } from "@/lib/auth";
import { BusinessQueryProvider } from "@/components/business-query-provider";
import { NotificationsWorkspace } from "@/components/notifications-workspace";

export default async function NotificationsPage({ params }: { params: Promise<{ shopId: string }> }) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) redirect("/login");
  const { shopId } = await params;
  return <BusinessQueryProvider><NotificationsWorkspace shopId={shopId} /></BusinessQueryProvider>;
}
