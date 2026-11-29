import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { auth } from "@/lib/auth";
import { ShopDetail } from "@/components/shop-detail";

export default async function ShopPage({ params }: { params: Promise<{ shopId: string }> }) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) redirect("/login");
  const { shopId } = await params;
  return <ShopDetail shopId={shopId} />;
}
