/** Old bookmarks land here without being asked for unsupported credentials. */
export default function LocalEntry() {
  return (
    <main className="min-h-screen flex items-center justify-center p-6 bg-[var(--bg-primary)] text-[var(--text-primary)]">
      <section className="surface-card max-w-lg p-6 md:p-8">
        <p className="text-xs font-semibold uppercase tracking-widest text-[var(--accent-primary)]">Local workspace</p>
        <h1 className="mt-2 text-2xl font-semibold">Open Orpaq AI</h1>
        <p className="mt-4 text-sm text-[var(--text-secondary)]">
          No account or password is required. Research stays in the local database on this computer.
        </p>
        <p className="mt-3 text-sm">This is not an authenticated or shared service. Use it only on loopback.</p>
        <a href="/" className="btn-primary inline-block mt-6 px-4 py-3 text-sm">Open local dashboard</a>
      </section>
    </main>
  );
}
