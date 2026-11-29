import { notFound } from "next/navigation";
import { BusinessWorkspace } from "@/components/business-workspace";
import { businessSections, type BusinessSection } from "@/lib/business-sections";

export default async function BusinessSectionPage({ params }: { params: Promise<{ shopId: string; section: string }> }) {
  const { shopId, section } = await params;
  if (!businessSections.includes(section as BusinessSection) || section === "overview") notFound();
  return <BusinessWorkspace shopId={shopId} section={section as BusinessSection} />;
}
