import { NextResponse } from "next/server";
import { getBackendReadiness } from "@/lib/backend";

export async function GET() {
  const readiness = await getBackendReadiness();
  return NextResponse.json(readiness, {
    status: readiness.status === "ready" ? 200 : 503,
  });
}
