"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth-context";

const LINKS = [
  { href: "/", label: "Dashboard" },
  { href: "/leaderboard", label: "Leaderboard" },
  { href: "/insights", label: "AI Insights" },
  { href: "/connections", label: "Connections" },
];

export function NavBar() {
  const { user, logout } = useAuth();
  const pathname = usePathname();
  return (
    <nav className="nav">
      <Link href="/" className="brand">
        Creator<span>Pulse</span>
      </Link>
      {user && (
        <div className="links">
          {LINKS.map((l) => (
            <Link key={l.href} href={l.href} className={pathname === l.href ? "active" : ""}>
              {l.label}
            </Link>
          ))}
          <span className="badge">{user.role}</span>
          <button className="btn secondary" onClick={logout}>
            Sign out
          </button>
        </div>
      )}
    </nav>
  );
}
