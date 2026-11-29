import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { auth } from "@/lib/auth";
import { BusinessQueryProvider } from "@/components/business-query-provider";

export default async function OperationsLayout({ children }: { children: React.ReactNode }) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) redirect("/login");
  return <BusinessQueryProvider>{children}</BusinessQueryProvider>;
}
