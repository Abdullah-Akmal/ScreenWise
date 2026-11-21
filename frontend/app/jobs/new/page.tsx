"use client";

import { useState, Suspense } from "react";
import { useRouter } from "next/navigation";
import { fetcher } from "@/lib/api";

function CreateJobContent() {
  const router = useRouter();
  const [jdText, setJdText] = useState("");
  const [title, setTitle] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError("");

    try {
      const job = await fetcher("/jobs", {
        method: "POST",
        body: JSON.stringify({ jd_text: jdText, title: title || undefined }),
      });
      router.push(`/jobs/${job.id}`);
    } catch (err: any) {
      setError(err.message);
      setLoading(false);
    }
  };

  return (
    <div className="max-w-2xl mx-auto p-8">
      <h1 className="text-2xl font-bold mb-6">Create New Job</h1>
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="block text-sm font-medium">Job Title (Optional)</label>
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="w-full border p-2 rounded"
            placeholder="e.g. Senior Python Developer"
          />
        </div>
        <div>
          <label className="block text-sm font-medium">Job Description</label>
          <textarea
            value={jdText}
            onChange={(e) => setJdText(e.target.value)}
            className="w-full border p-2 rounded h-64"
            required
            placeholder="Paste the full job description here..."
          />
        </div>
        {error && <p className="text-red-500">{error}</p>}
        <button
          type="submit"
          disabled={loading}
          className="bg-blue-600 text-white px-4 py-2 rounded"
        >
          {loading ? "Creating..." : "Create Job"}
        </button>
      </form>
    </div>
  );
}

export default function CreateJobPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center">Loading...</div>}>
      <CreateJobContent />
    </Suspense>
  );
}
