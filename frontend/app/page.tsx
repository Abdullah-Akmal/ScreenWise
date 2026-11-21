import Link from "next/link";

const features = [
  ["Evidence-backed screening", "Every score shows the CV evidence behind it, including missing skills and verification flags."],
  ["Consistent ranking", "A shared scoring profile keeps every candidate aligned to the same job requirements and weights."],
  ["Simple interview booking", "Shortlisted candidates choose an available time and receive a calendar invite with a Meet link."],
];

export default function Home() {
  return (
    <main className="min-h-screen bg-slate-950 text-white">
      <nav className="mx-auto flex max-w-6xl items-center justify-between px-6 py-6">
        <Link href="/" className="text-xl font-bold tracking-tight">ScreenWise</Link>
        <div className="flex items-center gap-3 text-sm">
          <Link href="/login" className="rounded px-4 py-2 text-slate-200 hover:text-white">Log in</Link>
          <Link href="/signup" className="rounded-lg bg-blue-500 px-4 py-2 font-semibold hover:bg-blue-400">Start a pilot</Link>
        </div>
      </nav>

      <section className="mx-auto grid max-w-6xl gap-12 px-6 pb-24 pt-16 lg:grid-cols-[1.1fr_0.9fr] lg:items-center lg:pt-24">
        <div>
          <p className="mb-5 text-sm font-semibold uppercase tracking-[0.25em] text-blue-300">AI recruiting, with receipts</p>
          <h1 className="max-w-3xl text-5xl font-bold leading-tight tracking-tight sm:text-6xl">
            Turn hundreds of CVs into a shortlist you can trust.
          </h1>
          <p className="mt-6 max-w-2xl text-lg leading-8 text-slate-300">
            ScreenWise extracts requirements, ranks candidates against the same criteria, explains every score, and books interviews automatically.
          </p>
          <div className="mt-8 flex flex-wrap gap-4">
            <Link href="/signup" className="rounded-lg bg-blue-500 px-6 py-3 font-semibold hover:bg-blue-400">Start your free pilot</Link>
            <a href="#how-it-works" className="rounded-lg border border-slate-700 px-6 py-3 font-semibold text-slate-200 hover:border-slate-500">See how it works</a>
          </div>
          <p className="mt-5 text-sm text-slate-400">Built for small and mid-size hiring teams. No black-box scores.</p>
        </div>
        <div className="rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-2xl shadow-blue-950/30">
          <div className="mb-6 flex items-center justify-between">
            <span className="text-sm text-slate-400">Senior Python Developer</span>
            <span className="rounded-full bg-emerald-400/10 px-3 py-1 text-xs font-medium text-emerald-300">12 candidates processed</span>
          </div>
          <div className="space-y-3">
            {[["Ayesha Khan", "92", "Strong match"], ["Omar Farooq", "81", "Good match"], ["Bilal Ahmed", "58", "Possible"]].map(([name, score, band], index) => (
              <div key={name} className="flex items-center gap-4 rounded-xl bg-slate-800 p-4">
                <span className="w-5 text-sm text-slate-500">{index + 1}</span>
                <div className="min-w-0 flex-1">
                  <p className="font-medium">{name}</p>
                  <p className="text-xs text-slate-400">{band} · evidence attached</p>
                </div>
                <span className="text-2xl font-bold text-blue-300">{score}</span>
              </div>
            ))}
          </div>
          <p className="mt-5 text-center text-xs text-slate-500">Example dashboard preview</p>
        </div>
      </section>

      <section id="how-it-works" className="border-t border-slate-800 bg-slate-900/60">
        <div className="mx-auto grid max-w-6xl gap-5 px-6 py-20 md:grid-cols-3">
          {features.map(([title, description]) => (
            <article key={title} className="rounded-xl border border-slate-800 bg-slate-950 p-6">
              <h2 className="text-lg font-semibold">{title}</h2>
              <p className="mt-3 text-sm leading-6 text-slate-400">{description}</p>
            </article>
          ))}
        </div>
      </section>

      <footer className="mx-auto flex max-w-6xl flex-col gap-3 px-6 py-8 text-sm text-slate-500 sm:flex-row sm:items-center sm:justify-between">
        <span>ScreenWise · Fairer, faster hiring decisions</span>
        <Link href="/signup" className="text-blue-300 hover:text-blue-200">Book a pilot →</Link>
      </footer>
    </main>
  );
}
