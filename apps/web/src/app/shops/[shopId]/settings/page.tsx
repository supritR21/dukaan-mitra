import { ShopDetail } from "@/components/shop-detail";

export default async function SettingsPage({ params }: { params: Promise<{ shopId: string }> }) {
  const { shopId } = await params;
  return <ShopDetail shopId={shopId} view="settings" />;
}
