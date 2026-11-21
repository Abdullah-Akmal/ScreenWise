"use client";

import { useEffect, useState } from "react";
import { fetcher } from "@/lib/api";

type InterviewType = {
  id: string;
  name: string;
  duration_min: number;
  buffer_min: number;
  interviewer_ids: string[];
  interviewers: string[];
  working_hours: { days: number[]; start: string; end: string };
};

type TeamMember = { id: string; name: string };

export default function SettingsPage() {
  const [settings, setSettings] = useState<Record<string, unknown> | null>(null);
  const [members, setMembers] = useState<TeamMember[]>([]);
  const [types, setTypes] = useState<InterviewType[]>([]);
  const [form, setForm] = useState({ name: "Screening call", duration_min: 30, buffer_min: 15, interviewer_id: "" });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState({ category: "product", rating: 5, message: "" });

  const load = async () => {
    try {
      const [org, team, interviewTypes] = await Promise.all([
        fetcher("/settings"),
        fetcher("/team"),
        fetcher("/interview-types"),
      ]);
      setSettings(org);
      setMembers(team);
      setTypes(interviewTypes);
      setForm((current) => ({ ...current, interviewer_id: current.interviewer_id || team[0]?.id || "" }));
    } catch (err) {
      setError((err as Error).message);
    }
  };

  useEffect(() => {
    void Promise.all([fetcher("/settings"), fetcher("/team"), fetcher("/interview-types")])
      .then(([org, team, interviewTypes]) => {
        setSettings(org);
        setMembers(team);
        setTypes(interviewTypes);
        setForm((current) => ({ ...current, interviewer_id: current.interviewer_id || team[0]?.id || "" }));
      })
      .catch((err) => setError((err as Error).message));
  }, []);

  const connectGoogle = async () => {
    try {
      const result = await fetcher("/integrations/google/start");
      window.location.assign(result.url);
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const createType = async (event: React.FormEvent) => {
    event.preventDefault();
    setMessage("");
    setError("");
    try {
      await fetcher("/interview-types", {
        method: "POST",
        body: JSON.stringify({
          name: form.name,
          duration_min: form.duration_min,
          buffer_min: form.buffer_min,
          interviewer_ids: [form.interviewer_id],
          working_hours: { days: [0, 1, 2, 3, 4], start: "09:00", end: "17:00" },
        }),
      });
      setMessage("Interview type created.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const submitFeedback = async (event: React.FormEvent) => {
    event.preventDefault();
    setMessage("");
    setError("");
    try {
      await fetcher("/feedback", { method: "POST", body: JSON.stringify(feedback) });
      setFeedback({ category: "product", rating: 5, message: "" });
      setMessage("Thanks - your feedback was recorded.");
    } catch (err) {
      setError((err as Error).message);
    }
  };

  if (!settings) return <main className="p-8">{error || "Loading settings..."}</main>;

  return (
    <main className="mx-auto max-w-4xl space-y-8 p-8">
      <h1 className="text-3xl font-bold">Settings</h1>
      {message && <p className="rounded bg-green-50 p-3 text-green-700">{message}</p>}
      {error && <p className="rounded bg-red-50 p-3 text-red-700">{error}</p>}

      <section className="rounded-lg border bg-white p-6 shadow">
        <h2 className="mb-2 text-xl font-semibold">Google Calendar</h2>
        <p className="mb-4 text-sm text-gray-600">Connect a recruiter calendar to include Google busy times and create Meet links.</p>
        <button className="rounded bg-blue-600 px-4 py-2 text-white" onClick={connectGoogle}>Connect Google Calendar</button>
      </section>

      <section className="rounded-lg border bg-white p-6 shadow">
        <h2 className="mb-2 text-xl font-semibold">Pilot onboarding</h2>
        <p className="mb-4 text-sm text-gray-600">Complete these steps before inviting your hiring team.</p>
        <ol className="list-inside list-decimal space-y-2 text-sm text-gray-700">
          <li>Create a job and add its scoring criteria.</li>
          <li>Upload sample CVs and review evidence-backed scores.</li>
          <li>Configure an interview type and connect a calendar.</li>
          <li>Invite a candidate using the booking link.</li>
        </ol>
      </section>

      <section className="rounded-lg border bg-white p-6 shadow">
        <h2 className="mb-2 text-xl font-semibold">Share pilot feedback</h2>
        <p className="mb-4 text-sm text-gray-600">Tell us what would make ScreenWise more useful for your team.</p>
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={submitFeedback}>
          <select className="rounded border p-2" value={feedback.category} onChange={(event) => setFeedback({ ...feedback, category: event.target.value })}>
            <option value="product">Product experience</option>
            <option value="screening">CV screening</option>
            <option value="scheduling">Interview scheduling</option>
            <option value="other">Other</option>
          </select>
          <select className="rounded border p-2" value={feedback.rating} onChange={(event) => setFeedback({ ...feedback, rating: Number(event.target.value) })}>
            {[5, 4, 3, 2, 1].map((rating) => <option key={rating} value={rating}>{rating}/5</option>)}
          </select>
          <textarea className="rounded border p-2 sm:col-span-2" rows={4} minLength={3} maxLength={4000} required value={feedback.message} onChange={(event) => setFeedback({ ...feedback, message: event.target.value })} placeholder="What worked well, and what should we improve?" />
          <button className="rounded bg-blue-600 px-4 py-2 text-white sm:col-span-2" type="submit">Send feedback</button>
        </form>
      </section>

      <section className="rounded-lg border bg-white p-6 shadow">
        <h2 className="mb-4 text-xl font-semibold">Interview types</h2>
        <div className="mb-6 space-y-2">
          {types.map((type) => (
            <div key={type.id} className="rounded bg-gray-50 p-3 text-sm">
              <strong>{type.name}</strong> · {type.duration_min} minutes · {type.buffer_min} minute buffer
              <span className="ml-2 text-gray-500">({type.interviewers.join(", ")})</span>
            </div>
          ))}
          {!types.length && <p className="text-sm text-gray-500">No interview types configured.</p>}
        </div>
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={createType}>
          <input className="rounded border p-2" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder="Name" required />
          <select className="rounded border p-2" value={form.interviewer_id} onChange={(event) => setForm({ ...form, interviewer_id: event.target.value })} required>
            <option value="">Select interviewer</option>
            {members.map((member) => <option key={member.id} value={member.id}>{member.name}</option>)}
          </select>
          <input className="rounded border p-2" type="number" min="10" max="480" value={form.duration_min} onChange={(event) => setForm({ ...form, duration_min: Number(event.target.value) })} />
          <input className="rounded border p-2" type="number" min="0" max="120" value={form.buffer_min} onChange={(event) => setForm({ ...form, buffer_min: Number(event.target.value) })} />
          <button className="rounded bg-green-600 px-4 py-2 text-white sm:col-span-2" type="submit">Add interview type</button>
        </form>
      </section>
    </main>
  );
}
