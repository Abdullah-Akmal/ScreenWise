"use client";

import { useEffect, useState, useCallback, Suspense } from "react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { fetcher } from "@/lib/api";
import Link from "next/link";

type Application = {
  id: string;
  stage: string;
  status: string;
  error?: string | null;
  knockout_override: boolean;
  candidate: { label: string; anonymised?: boolean };
  score?: {
    overall?: number;
    jd_match?: number;
    criteria_score?: number | null;
    quality_score?: number;
    band?: string;
    confidence?: string;
    knockout_failed?: boolean;
    missing_skills?: string[];
    demo?: boolean;
  } | null;
};

function ApplicationsContent() {
  const { id } = useParams();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkAction, setBulkAction] = useState<"shortlist" | "reject" | "hold">("shortlist");
  const [confirmReject, setConfirmReject] = useState(false);
  const query = searchParams.toString();
  const page = Number(searchParams.get("page") || "1");
  const pageSize = Number(searchParams.get("page_size") || "50");
  const tab = searchParams.get("tab") || "ranked";
  const stage = searchParams.get("stage") || "";
  const minScore = searchParams.get("minScore") || "";
  const maxScore = searchParams.get("maxScore") || "";
  const missingSkill = searchParams.get("missingSkill") || "";
  const q = searchParams.get("q") || "";
  const sort = searchParams.get("sort") || "overall";
  const order = searchParams.get("order") || "desc";

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      setData(await fetcher(`/jobs/${id}/applications${query ? `?${query}` : ""}`));
    } finally {
      setLoading(false);
    }
  }, [id, query]);

  useEffect(() => {
    let active = true;

    fetcher(`/jobs/${id}/applications${query ? `?${query}` : ""}`)
      .then((nextData) => {
        if (active) setData(nextData);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [id, query]);

  const handleSort = (col: string) => {
    const newOrder = sort === col && order === "desc" ? "asc" : "desc";
    const params = new URLSearchParams(searchParams.toString());
    params.set("sort", col);
    params.set("order", newOrder);
    params.set("page", "1");
    router.push(`/jobs/${id}/applications?${params.toString()}`);
  };

  const handlePageChange = (newPage: number) => {
    const params = new URLSearchParams(searchParams.toString());
    params.set("page", String(newPage));
    router.push(`/jobs/${id}/applications?${params.toString()}`);
  };

  const handleFilterChange = (key: string, value: string) => {
    const params = new URLSearchParams(searchParams.toString());
    if (value) params.set(key, value);
    else params.delete(key);
    params.set("page", "1");
    router.push(`/jobs/${id}/applications?${params.toString()}`);
  };

  const toggleSelect = (appId: string) => {
    setSelectedIds(prev => prev.includes(appId) ? prev.filter(x => x !== appId) : [...prev, appId]);
  };

  const toggleSelectAll = () => {
    if (selectedIds.length === data?.items.length) {
      setSelectedIds([]);
    } else {
      setSelectedIds(data?.items.map((a: Application) => a.id) || []);
    }
  };

  const handleBulkAction = async () => {
    if (!selectedIds.length) return;
    if (bulkAction === "reject" && !confirmReject) {
      setConfirmReject(true);
      return;
    }
    try {
      await fetcher(`/applications/bulk`, {
        method: "POST",
        body: JSON.stringify({ ids: selectedIds, action: bulkAction, confirm: true }),
      });
      setSelectedIds([]);
      setConfirmReject(false);
      fetchData();
    } catch (err) {
      alert((err as Error).message);
    }
  };

  const getBandColor = (band: string) => {
    switch (band) {
      case "Strong match": return "bg-green-100 text-green-800";
      case "Good match": return "bg-blue-100 text-blue-800";
      case "Possible": return "bg-yellow-100 text-yellow-800";
      default: return "bg-red-100 text-red-800";
    }
  };

  if (loading) return <div className="p-8 text-center">Loading candidates...</div>;

  const totalPages = Math.ceil((data?.total || 0) / pageSize);

  return (
    <div className="p-6">
      {/* Header with tabs */}
      <div className="mb-6 flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold">Candidates</h1>
          <div className="flex items-center gap-4 text-sm text-gray-500">
            <span>Total: {data?.total || 0}</span>
            <span className="text-gray-300">|</span>
            <span>Ranked: {data?.tabs.ranked || 0}</span>
            <span className="text-gray-300">|</span>
            <span className="text-red-500">Knockout: {data?.tabs.knockout || 0}</span>
            <span className="text-gray-300">|</span>
            <span className="text-gray-400">Unprocessed: {data?.tabs.unprocessed || 0}</span>
          </div>
        </div>

        {/* Tabs */}
        <div className="flex gap-2 border-b">
          {[
            { key: "ranked", label: "Ranked" },
            { key: "knockout", label: "Knockout" },
            { key: "unprocessed", label: "Unprocessed" },
          ].map(t => (
            <button
              key={t.key}
              onClick={() => handleFilterChange("tab", t.key)}
              className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors ${
                tab === t.key ? "border-blue-600 text-blue-600" : "border-transparent text-gray-500 hover:text-gray-700"
              }`}
            >
              {t.label} ({data?.tabs[t.key as keyof typeof data.tabs] || 0})
            </button>
          ))}
        </div>

        {/* Filters */}
        <div className="flex flex-wrap gap-4">
          <select
            value={stage}
            onChange={e => handleFilterChange("stage", e.target.value)}
            className="border px-3 py-2 rounded text-sm"
          >
            <option value="">All Stages</option>
            <option value="applied">Applied</option>
            <option value="shortlisted">Shortlisted</option>
            <option value="hold">Hold</option>
            <option value="rejected">Rejected</option>
            <option value="interview">Interview</option>
          </select>

          <input
            type="number"
            min="0"
            max="100"
            placeholder="Min Score"
            value={minScore}
            onChange={e => handleFilterChange("minScore", e.target.value)}
            className="w-24 border px-2 py-1 rounded text-sm"
          />
          <input
            type="number"
            min="0"
            max="100"
            placeholder="Max Score"
            value={maxScore}
            onChange={e => handleFilterChange("maxScore", e.target.value)}
            className="w-24 border px-2 py-1 rounded text-sm"
          />
          <input
            type="text"
            placeholder="Missing skill"
            value={missingSkill}
            onChange={e => handleFilterChange("missingSkill", e.target.value)}
            className="w-40 border px-2 py-1 rounded text-sm"
          />
          <input
            type="text"
            placeholder="Search name/email"
            value={q}
            onChange={e => handleFilterChange("q", e.target.value)}
            className="w-48 border px-2 py-1 rounded text-sm"
          />
        </div>
      </div>

      {/* Bulk actions bar */}
      {selectedIds.length > 0 && (
        <div className="mb-4 p-4 bg-blue-50 rounded-lg flex items-center gap-4 flex-wrap">
          <span>{selectedIds.length} selected</span>
          <select
            value={bulkAction}
            onChange={e => setBulkAction(e.target.value as "shortlist" | "reject" | "hold")}
            className="border px-3 py-1 rounded text-sm"
          >
            <option value="shortlist">Shortlist</option>
            <option value="reject">Reject</option>
            <option value="hold">Hold</option>
          </select>
          <button
            onClick={handleBulkAction}
            className="bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700"
          >
            Apply
          </button>
          {selectedIds.length >= 2 && selectedIds.length <= 4 && (
            <button
              onClick={() => router.push(`/jobs/${id}/compare?ids=${selectedIds.join(",")}`)}
              className="bg-purple-600 text-white px-4 py-2 rounded hover:bg-purple-700"
            >
              Compare ({selectedIds.length})
            </button>
          )}
          {confirmReject && (
            <span className="text-red-600 text-sm">Confirm rejection? Click Apply again.</span>
          )}
          <button
            onClick={() => setSelectedIds([])}
            className="text-gray-500 hover:text-gray-700"
          >
            Clear
          </button>
        </div>
      )}

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-gray-200">
          <thead className="bg-gray-50 sticky top-0 z-10">
            <tr>
              <th className="px-4 py-3 text-left">
                <input
                  type="checkbox"
                  checked={selectedIds.length === data?.items.length && data?.items.length > 0}
                  onChange={toggleSelectAll}
                  className="rounded"
                />
              </th>
              <th className="px-4 py-3 text-left">
                <button onClick={() => handleSort("overall")} className="flex items-center gap-1 text-xs font-medium text-gray-500 uppercase hover:text-gray-700">
                  Candidate
                </button>
              </th>
              <th className="px-4 py-3 text-left">
                <button onClick={() => handleSort("overall")} className="flex items-center gap-1 text-xs font-medium text-gray-500 uppercase hover:text-gray-700">
                  Overall {sort === "overall" && (order === "desc" ? "↓" : "↑")}
                </button>
              </th>
              <th className="px-4 py-3 text-left">
                <button onClick={() => handleSort("jd_match")} className="flex items-center gap-1 text-xs font-medium text-gray-500 uppercase hover:text-gray-700">
                  JD Match {sort === "jd_match" && (order === "desc" ? "↓" : "↑")}
                </button>
              </th>
              <th className="px-4 py-3 text-left">
                <button onClick={() => handleSort("criteria_score")} className="flex items-center gap-1 text-xs font-medium text-gray-500 uppercase hover:text-gray-700">
                  Criteria {sort === "criteria_score" && (order === "desc" ? "↓" : "↑")}
                </button>
              </th>
              <th className="px-4 py-3 text-left">
                <button onClick={() => handleSort("quality_score")} className="flex items-center gap-1 text-xs font-medium text-gray-500 uppercase hover:text-gray-700">
                  Quality {sort === "quality_score" && (order === "desc" ? "↓" : "↑")}
                </button>
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Band</th>
              <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Conf.</th>
              <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Missing</th>
              <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Stage</th>
              <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Status</th>
            </tr>
          </thead>
          <tbody className="bg-white divide-y divide-gray-200">
            {data?.items.map((app: Application) => (
              <tr key={app.id} className={app.score?.knockout_failed && !app.knockout_override ? "bg-red-50" : ""}>
                <td className="px-4 py-3">
                  <input
                    type="checkbox"
                    checked={selectedIds.includes(app.id)}
                    onChange={() => toggleSelect(app.id)}
                    className="rounded"
                  />
                </td>
                <td className="px-4 py-3">
                  <Link href={`/candidates/${app.id}`} className="font-medium hover:underline">
                    {app.candidate.label}
                  </Link>
                  {app.candidate.anonymised && <span className="ml-2 text-xs text-gray-500">(anonymised)</span>}
                  {app.score?.demo && <span className="ml-2 text-xs bg-gray-100 text-gray-600 px-1 rounded">demo</span>}
                </td>
                <td className="px-4 py-3 font-mono font-semibold">{app.score?.overall ?? "—"}</td>
                <td className="px-4 py-3 font-mono text-blue-600">{app.score?.jd_match ? Math.round(app.score.jd_match) : "—"}</td>
                <td className="px-4 py-3 font-mono text-purple-600">{app.score?.criteria_score ? Math.round(app.score.criteria_score) : "—"}</td>
                <td className="px-4 py-3 font-mono text-indigo-600">{app.score?.quality_score ? Math.round(app.score.quality_score) : "—"}</td>
                <td className="px-4 py-3">
                  <span className={`inline-block px-2 py-1 rounded-full text-xs font-medium ${getBandColor(app.score?.band || "")}`}>
                    {app.score?.band || "—"}
                  </span>
                </td>
                <td className="px-4 py-3 text-center">
                  <span className={`inline-block px-2 py-1 rounded text-xs font-medium ${
                    app.score?.confidence === "High" ? "bg-green-100 text-green-800" :
                    app.score?.confidence === "Medium" ? "bg-yellow-100 text-yellow-800" :
                    "bg-red-100 text-red-800"
                  }`}>
                    {app.score?.confidence || "—"}
                  </span>
                </td>
                <td className="px-4 py-3 text-sm text-gray-600">
                  {app.score?.missing_skills?.length ? (
                    <span className="text-red-500">{app.score.missing_skills.slice(0, 3).join(", ")}{app.score.missing_skills.length > 3 ? "…" : ""}</span>
                  ) : (
                    <span className="text-green-500">None</span>
                  )}
                </td>
                <td className="px-4 py-3">
                  <select
                    value={app.stage}
                    onChange={e => fetcher(`/applications/${app.id}`, { method: "PATCH", body: JSON.stringify({ stage: e.target.value }) }).then(fetchData)}
                    className="border px-2 py-1 rounded text-sm"
                  >
                    <option value="applied">Applied</option>
                    <option value="shortlisted">Shortlisted</option>
                    <option value="hold">Hold</option>
                    <option value="rejected">Rejected</option>
                    <option value="interview">Interview</option>
                  </select>
                </td>
                <td className="px-4 py-3 text-sm">
                  <span className={`inline-block px-2 py-1 rounded-full text-xs ${
                    app.status === "scored" ? "bg-green-100 text-green-800" :
                    app.status === "failed" ? "bg-red-100 text-red-800" :
                    app.status === "processing" ? "bg-yellow-100 text-yellow-800" :
                    "bg-gray-100 text-gray-800"
                  }`}>
                    {app.status}
                  </span>
                  {app.error && <span className="text-red-500 ml-1">({app.error})</span>}
                  {app.score?.knockout_failed && !app.knockout_override && (
                    <span className="ml-1 text-red-600 text-xs">⚠ Knockout</span>
                  )}
                  {app.knockout_override && (
                    <span className="ml-1 text-amber-600 text-xs">✓ Override</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="mt-6 flex items-center justify-center gap-2">
          <button
            onClick={() => handlePageChange(page - 1)}
            disabled={page <= 1}
            className="px-3 py-1 border rounded disabled:opacity-50"
          >
            Prev
          </button>
          <span className="px-3">Page {page} of {totalPages}</span>
          <button
            onClick={() => handlePageChange(page + 1)}
            disabled={page >= totalPages}
            className="px-3 py-1 border rounded disabled:opacity-50"
          >
            Next
          </button>
        </div>
      )}
    </div>
  );
}

export default function ApplicationsPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center">Loading candidates...</div>}>
      <ApplicationsContent />
    </Suspense>
  );
}