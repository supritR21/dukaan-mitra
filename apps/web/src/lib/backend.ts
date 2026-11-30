export type Readiness = {
  status: "ready" | "unavailable";
  services?: { database: string; redis: string };
};

export async function getBackendReadiness(): Promise<Readiness> {
  const baseUrl = process.env.BACKEND_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
  try {
    const response = await fetch(`${baseUrl}/health/ready`, {
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    if (!response.ok) return { status: "unavailable" };
    return (await response.json()) as Readiness;
  } catch {
    return { status: "unavailable" };
  }
}
