"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { authClient } from "@/lib/auth-client";

export function AuthForm({ mode, googleEnabled, googleError = false }: { mode: "login" | "register"; googleEnabled: boolean; googleError?: boolean }) {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(googleError ? "Google sign-in could not be completed. Please try again." : "");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = mode === "register"
        ? await authClient.signUp.email({ name, email, password })
        : await authClient.signIn.email({ email, password });
      if (result.error) throw new Error(result.error.message ?? "Authentication failed.");
      router.push(mode === "register" ? "/onboarding" : "/shops");
      router.refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Authentication failed.");
    } finally {
      setBusy(false);
    }
  }

  async function signInWithGoogle() {
    setBusy(true);
    setError("");
    try {
      const result = await authClient.signIn.social({
        provider: "google",
        callbackURL: "/shops",
        newUserCallbackURL: "/onboarding",
        errorCallbackURL: mode === "register" ? "/register" : "/login",
      });
      if (result.error) throw new Error(result.error.message ?? "Google sign-in failed.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Google sign-in failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto mt-14 max-w-md rounded-3xl border border-teal-100 bg-white p-8 shadow-lg shadow-teal-900/5">
      <h1 className="text-3xl font-bold text-slate-900">{mode === "register" ? "Create your account" : "Welcome back"}</h1>
      <p className="mt-2 text-slate-600">{mode === "register" ? "Start managing your shop in your language." : "Sign in to open your shops."}</p>
      <form onSubmit={submit} className="mt-8 space-y-5">
        {mode === "register" && <label className="block text-sm font-medium">Your name<input required autoComplete="name" value={name} onChange={event => setName(event.target.value)} className="mt-2 w-full rounded-xl border border-slate-300 px-4 py-3" /></label>}
        <label className="block text-sm font-medium">Email<input required type="email" autoComplete="email" value={email} onChange={event => setEmail(event.target.value)} className="mt-2 w-full rounded-xl border border-slate-300 px-4 py-3" /></label>
        <label className="block text-sm font-medium">Password<input required type="password" minLength={mode === "register" ? 10 : undefined} autoComplete={mode === "register" ? "new-password" : "current-password"} value={password} onChange={event => setPassword(event.target.value)} className="mt-2 w-full rounded-xl border border-slate-300 px-4 py-3" /></label>
        {error && <p role="alert" className="rounded-xl bg-red-50 p-3 text-sm text-red-700">{error}</p>}
        <button disabled={busy} className="w-full rounded-xl bg-teal-800 px-5 py-3 font-semibold text-white disabled:opacity-50">{busy ? "Please wait…" : mode === "register" ? "Create account" : "Sign in"}</button>
      </form>
      {googleEnabled && <button type="button" disabled={busy} onClick={() => void signInWithGoogle()} className="mt-4 w-full rounded-xl border border-slate-300 px-5 py-3 font-semibold hover:bg-slate-50 disabled:opacity-50">Continue with Google</button>}
      <div className="mt-6 flex justify-between text-sm text-teal-800">
        <Link href={mode === "register" ? "/login" : "/register"}>{mode === "register" ? "Already have an account?" : "Create an account"}</Link>
        {mode === "login" && <Link href="/forgot-password">Forgot password?</Link>}
      </div>
    </div>
  );
}
