import { BusinessWorkspace } from "@/components/business-workspace";

export default async function OperationsPage({ params }: { params: Promise<{ shopId: string }> }) {
  const { shopId } = await params;
  return <BusinessWorkspace shopId={shopId} section="overview" />;
}
