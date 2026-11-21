"use client";

import { useEffect, useState, Suspense } from "react";
import { fetcher } from "@/lib/api";

function InterviewsContent() {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionLoading, setActionLoading] = useState<string | null>(null);

  const load = async () => {
    setError("");
    try {
      setData(await fetcher("/interviews"));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetcher("/interviews")
      .then(setData)
      .catch((err) => setError((err as Error).message))
      .finally(() => setLoading(false));
  }, []);

  const cancel = async (id: string) => {
    if (!window.confirm("Cancel this interview?")) return;
    setActionLoading(id);
    try {
      await fetcher(`/interviews/${id}/cancel`, { method: "POST" });
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setActionLoading(null);
    }
  };

  if (loading) return <div className="p-8 text-center">Loading interviews...</div>;
  if (!data) return <div className="p-8 text-center text-red-700">{error || "Failed to load interviews"}</div>;

  const { interviews, pending, timezone } = data;

  return (
    <div className="p-8 max-w-7xl mx-auto">
      <h1 className="text-3xl font-bold mb-8">Interviews</h1>
      <p className="text-sm text-gray-500 mb-4">Timezone: {timezone}</p>
      {error && <p className="mb-4 rounded border border-red-200 bg-red-50 p-3 text-red-700">{error}</p>}

      {/* Upcoming Interviews */}
      <div className="mb-12">
        <h2 className="text-xl font-semibold mb-4">Upcoming Interviews</h2>
        <div className="overflow-x-auto bg-white rounded-lg shadow">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Candidate</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Job</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Type</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Time</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="bg-white divide-y divide-gray-200">
              {interviews.map((iv: any) => (
                <tr key={iv.id}>
                  <td className="px-4 py-3 text-sm">{iv.candidate}</td>
                  <td className="px-4 py-3 text-sm">{iv.job_title}</td>
                  <td className="px-4 py-3 text-sm">{iv.type}</td>
                  <td className="px-4 py-3 text-sm">
                    {new Date(iv.start_at).toLocaleString()} - {new Date(iv.end_at).toLocaleTimeString()}
                  </td>
                  <td className="px-4 py-3 text-sm">
                    <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                      iv.status === "booked" ? "bg-green-100 text-green-800" : "bg-gray-100 text-gray-800"
                    }`}>
                      {iv.status}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-sm">
                    {iv.status === "booked" && (
                      <button
                        className="text-red-700 underline disabled:opacity-50"
                        disabled={actionLoading === iv.id}
                        onClick={() => cancel(iv.id)}
                      >
                        {actionLoading === iv.id ? "Cancelling..." : "Cancel"}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Pending Bookings */}
      <div>
        <h2 className="text-xl font-semibold mb-4">Pending Bookings</h2>
        <div className="overflow-x-auto bg-white rounded-lg shadow">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Candidate</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Job</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Type</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Invited</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Status</th>
              </tr>
            </thead>
            <tbody className="bg-white divide-y divide-gray-200">
              {pending.map((p: any) => (
                <tr key={p.application_id}>
                  <td className="px-4 py-3 text-sm">{p.candidate}</td>
                  <td className="px-4 py-3 text-sm">{p.job_title}</td>
                  <td className="px-4 py-3 text-sm">{p.type}</td>
                  <td className="px-4 py-3 text-sm">{new Date(p.invited_at).toLocaleDateString()}</td>
                  <td className="px-4 py-3 text-sm">
                    <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                      p.status === "waiting" ? "bg-blue-100 text-blue-800" :
                      p.status === "reminded" ? "bg-yellow-100 text-yellow-800" :
                      "bg-red-100 text-red-800"
                    }`}>
                      {p.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export default function InterviewsPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center">Loading interviews...</div>}>
      <InterviewsContent />
    </Suspense>
  );
}
