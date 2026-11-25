"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

export default function RegisterPage() {
  const { register } = useAuth();
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await register(email, password, fullName);
      router.replace("/connections");
    } catch (err) {
      setError((err as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form card" onSubmit={onSubmit}>
      <h2>Create your account</h2>
      <input placeholder="Full name" value={fullName} onChange={(e) => setFullName(e.target.value)} autoComplete="name" />
      <input type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
      <input
        type="password"
        placeholder="Password (10+ chars, letters and digits)"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        minLength={10}
        required
        autoComplete="new-password"
      />
      {error && <div className="error">{error}</div>}
      <button className="btn" disabled={busy}>{busy ? "Creating…" : "Create account"}</button>
      <div className="muted">
        Already registered? <Link href="/login" style={{ color: "#7c5cff" }}>Sign in</Link>
      </div>
    </form>
  );
}
