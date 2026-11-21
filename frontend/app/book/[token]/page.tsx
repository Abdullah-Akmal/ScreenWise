"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useParams } from "next/navigation";
import { fetcher } from "@/lib/api";

type Booking = {
  start_at: string;
  end_at: string;
  meet_link: string | null;
};

type BookingPage = {
  company: string;
  job_title: string;
  candidate_name: string;
  interview: { name: string; duration_min: number };
  booked: Booking | null;
  expired: boolean;
  can_change: boolean;
  slots: string[];
};

function formatSlot(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "full",
    timeStyle: "short",
  }).format(new Date(value));
}

function BookingContent() {
  const { token } = useParams<{ token: string }>();
  const [page, setPage] = useState<BookingPage | null>(null);
  const [selected, setSelected] = useState("");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const browserTimezone = useMemo(
    () => Intl.DateTimeFormat().resolvedOptions().timeZone,
    [],
  );

  const load = async () => {
    setError("");
    try {
      setPage(await fetcher(`/book/${token}`));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!token) return;
    fetcher(`/book/${token}`)
      .then(setPage)
      .catch((err) => setError((err as Error).message))
      .finally(() => setLoading(false));
  }, [token]);

  const submit = async (action: "book" | "reschedule" | "cancel") => {
    setSubmitting(true);
    setError("");
    try {
      if (action === "cancel") {
        await fetcher(`/book/${token}/reschedule`, {
          method: "POST",
          body: JSON.stringify({ action: "cancel" }),
        });
      } else {
        await fetcher(
          action === "book" ? `/book/${token}` : `/book/${token}/reschedule`,
          {
            method: "POST",
            body: JSON.stringify(
              action === "book"
                ? { start: selected, timezone: browserTimezone }
                : {
                    action: "reschedule",
                    start: selected,
                    timezone: browserTimezone,
                  },
            ),
          },
        );
      }

      setSelected("");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) return <main className="mx-auto max-w-2xl p-8">Loading booking page...</main>;
  if (error && !page) {
    return <main className="mx-auto max-w-2xl p-8 text-red-700">{error}</main>;
  }
  if (!page) return null;

  const canBook = Boolean(!page.expired && !page.booked && selected);
  const canReschedule = Boolean(page.can_change && selected);

  return (
    <main className="mx-auto max-w-2xl space-y-6 p-8">
      <header>
        <p className="text-sm text-gray-500">{page.company}</p>
        <h1 className="text-3xl font-bold">{page.interview.name}</h1>
        <p className="mt-2 text-gray-600">
          {page.job_title} · {page.interview.duration_min} minutes
        </p>
      </header>

      {error && <p className="rounded border border-red-200 bg-red-50 p-3 text-red-700">{error}</p>}
      {page.expired && <p className="rounded bg-yellow-50 p-4">This booking link has expired. Please ask the recruiter for a new link.</p>}

      {page.booked && (
        <section className="space-y-4 rounded-lg border bg-white p-6 shadow-sm">
          <h2 className="text-xl font-semibold">Your interview is booked</h2>
          <p>{formatSlot(page.booked.start_at)}</p>
          {page.booked.meet_link && (
            <a className="inline-block text-blue-700 underline" href={page.booked.meet_link} target="_blank" rel="noreferrer">
              Join Google Meet
            </a>
          )}
          {page.can_change && (
            <button
              className="block rounded bg-red-600 px-4 py-2 text-white disabled:opacity-50"
              disabled={submitting}
              onClick={() => submit("cancel")}
            >
              Cancel interview
            </button>
          )}
        </section>
      )}

      {!page.expired && (!page.booked || page.can_change) && (
        <section className="space-y-4 rounded-lg border bg-white p-6 shadow-sm">
          <h2 className="text-xl font-semibold">{page.booked ? "Choose a new time" : "Choose a time"}</h2>
          <select
            className="w-full rounded border p-3"
            value={selected}
            onChange={(event) => setSelected(event.target.value)}
          >
            <option value="">Select an available slot</option>
            {page.slots.map((slot) => (
              <option key={slot} value={slot}>{formatSlot(slot)}</option>
            ))}
          </select>
          <button
            className="rounded bg-blue-600 px-4 py-2 text-white disabled:opacity-50"
            disabled={submitting || !(page.booked ? canReschedule : canBook)}
            onClick={() => submit(page.booked ? "reschedule" : "book")}
          >
            {submitting ? "Saving..." : page.booked ? "Reschedule interview" : "Book interview"}
          </button>
        </section>
      )}
    </main>
  );
}

export default function BookingPage() {
  return (
    <Suspense fallback={<main className="mx-auto max-w-2xl p-8">Loading booking page...</main>}>
      <BookingContent />
    </Suspense>
  );
}
