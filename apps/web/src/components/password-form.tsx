"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { authClient } from "@/lib/auth-client";

export function PasswordForm({ mode, enabled = true }: { mode: "request" | "reset"; enabled?: boolean }) {
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const token = params.get("token");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      if (mode === "request") {
        const { error } = await authClient.requestPasswordReset({ email, redirectTo: `${window.location.origin}/reset-password` });
        if (error) throw new Error(error.message ?? "Could not request a reset link.");
        setMessage("If this address has an account, a reset link has been sent.");
      } else {
        if (!token) throw new Error("The reset link is invalid or expired.");
        const { error } = await authClient.resetPassword({ newPassword: password, token });
        if (error) throw new Error(error.message ?? "Could not reset password.");
        setMessage("Password updated. You can sign in now.");
      }
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="mx-auto mt-14 max-w-md rounded-3xl border border-teal-100 bg-white p-8">
    <h1 className="text-3xl font-bold">{mode === "request" ? "Reset your password" : "Choose a new password"}</h1>
    {mode === "request" && !enabled ? <p className="mt-5 text-amber-900">Password reset email is unavailable until the shop administrator configures SMTP.</p> :
      <form onSubmit={submit} className="mt-6 space-y-4">
        {mode === "request" ? <label className="block text-sm font-medium">Email<input required type="email" value={email} onChange={event => setEmail(event.target.value)} className="mt-2 w-full rounded-xl border p-3" /></label> : <label className="block text-sm font-medium">New password<input required type="password" minLength={10} value={password} onChange={event => setPassword(event.target.value)} className="mt-2 w-full rounded-xl border p-3" /></label>}
        <button disabled={busy || (mode === "reset" && !token)} className="w-full rounded-xl bg-teal-800 p-3 font-semibold text-white disabled:opacity-50">{busy ? "Please wait…" : "Continue"}</button>
      </form>}
    {message && <p role="status" className="mt-4 text-sm">{message}</p>}
    <Link href="/login" className="mt-6 inline-block text-sm text-teal-800">Back to sign in</Link>
  </div>;
}
