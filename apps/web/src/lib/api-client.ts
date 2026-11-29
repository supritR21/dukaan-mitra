import { authClient } from "@/lib/auth-client";

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
let pendingToken: Promise<string> | null = null;

function accessToken(): Promise<string> {
  if (!pendingToken) {
    pendingToken = authClient.token().then(({ data, error }) => {
      if (error || !data?.token) throw new Error("Please sign in again.");
      return data.token;
    }).finally(() => { pendingToken = null; });
  }
  return pendingToken;
}

export async function businessApi<T>(path: string, init?: RequestInit): Promise<T> {
  const token = await accessToken();
  const response = await fetch(`${apiUrl}/api/v1${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      ...init?.headers,
    },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(typeof payload.detail === "string" ? payload.detail : "Request failed.");
  }
  return response.json() as Promise<T>;
}

export async function businessHtml(path: string): Promise<string> {
  const token = await accessToken();
  const response = await fetch(`${apiUrl}/api/v1${path}`, {
    cache: "no-store",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error("Could not download invoice.");
  return response.text();
}

export async function businessStream(path: string, body: object,
  onEvent: (event: string, payload: Record<string, unknown>) => void): Promise<void> {
  const token = await accessToken();
  const response = await fetch(`${apiUrl}/api/v1${path}`, {
    method: "POST", cache: "no-store",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify(body),
  });
  if (!response.ok || !response.body) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(typeof payload.detail === "string" ? payload.detail : "Assistant stream failed.");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let completed = false;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const raw = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const name = raw.split("\n").find(line => line.startsWith("event: "))?.slice(7) ?? "message";
      const data = raw.split("\n").find(line => line.startsWith("data: "))?.slice(6);
      if (data) {
        onEvent(name, JSON.parse(data));
        if (name === "done") completed = true;
      }
      boundary = buffer.indexOf("\n\n");
    }
  }
  if (!completed) throw new Error("Assistant connection ended before a result was received.");
}

export type Shop = {
  id: string;
  name: string;
  category: string;
  owner_name: string;
  location: string;
  currency: string;
  preferred_language: string;
  confirmation_mode: "always" | "quick";
  quick_action_limit: string;
  role: "owner" | "employee";
  is_demo: boolean;
  demo_purchase_budget: string | null;
};

export type Product = {
  id: string;
  sku: string;
  name: string;
  aliases: string[];
  unit: string;
  purchase_price: string;
  selling_price: string;
  quantity: string;
  expiry_date: string | null;
  category_id?: string | null;
  minimum_stock?: string;
  active?: boolean;
};
