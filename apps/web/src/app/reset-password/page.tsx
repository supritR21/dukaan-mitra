import { Suspense } from "react";
import { PasswordForm } from "@/components/password-form";

export default function ResetPasswordPage() {
  return <main className="min-h-screen px-6 py-8"><Suspense><PasswordForm mode="reset" /></Suspense></main>;
}
