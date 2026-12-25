'use client';

import { useEffect, useState, ReactNode } from 'react';
import { localResearchBase } from './research-api';

/**
 * A local-only UI gate, not authentication. Children must not mount until the
 * browser origin and configured API origin are both loopback.
 */
export function LocalWorkspaceGate({ children }: { children: ReactNode }) {
  const [access, setAccess] = useState<'checking' | 'local' | 'blocked'>('checking');

  useEffect(() => {
    try {
      localResearchBase(process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1', window.location.origin);
      setAccess('local');
    } catch {
      setAccess('blocked');
    }
  }, []);

  if (access === 'local') return <>{children}</>;

  return (
    <main className="min-h-screen flex items-center justify-center p-6 bg-[var(--bg-primary)] text-[var(--text-primary)]">
      <section className="surface-card max-w-lg p-6 md:p-8">
        <h1 className="text-2xl font-semibold">Orpaq AI</h1>
        {access === 'checking' ? (
          <p role="status" className="mt-4 text-[var(--text-secondary)]">Checking local workspace…</p>
        ) : (
          <div role="alert" className="mt-4 space-y-3 text-sm">
            <h2 className="text-lg font-semibold">Local workspace unavailable</h2>
            <p>Open the dashboard and configured API on loopback addresses on this computer.</p>
            <p>Orpaq has no account authentication. Do not enter credentials, proxy it, or expose it to a public network.</p>
            <p className="text-[var(--text-secondary)]">Start the local launchers, then open http://127.0.0.1:3001.</p>
          </div>
        )}
      </section>
    </main>
  );
}
