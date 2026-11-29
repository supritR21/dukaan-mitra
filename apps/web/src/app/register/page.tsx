import { AuthForm } from "@/components/auth-form";

export const dynamic = "force-dynamic";

export default function RegisterPage() {
  return <main className="min-h-screen px-6 py-8"><AuthForm mode="register" googleEnabled={Boolean(process.env.GOOGLE_CLIENT_ID && process.env.GOOGLE_CLIENT_SECRET)} /></main>;
}
