import { Suspense } from "react";
import { PasswordForm } from "@/components/password-form";

export const dynamic = "force-dynamic";

export default function ForgotPasswordPage() {
  return <main className="min-h-screen px-6 py-8"><Suspense><PasswordForm mode="request" enabled={Boolean(process.env.SMTP_HOST && process.env.SMTP_FROM)} /></Suspense></main>;
}
