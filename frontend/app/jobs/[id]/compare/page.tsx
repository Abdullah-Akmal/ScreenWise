"use client";

import { useEffect, useState, Suspense } from "react";
import { useParams, useSearchParams } from "next/navigation";
import Link from "next/link";
import { fetcher } from "@/lib/api";

function CompareContent() {
  const { id } = useParams();
  const searchParams = useSearchParams();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  const ids = searchParams.get("ids")?.split(",").filter(Boolean) || [];
  const idsKey = ids.join(",");
  const idsLength = ids.length;

  useEffect(() => {
    if (id && idsLength >= 2 && idsLength <= 4) {
      fetcher(`/jobs/${id}/compare?ids=${idsKey}`)
        .then(setData)
        .finally(() => setLoading(false));
    }
  }, [id, idsKey, idsLength]);

  // ... rest of component

  const getBandColor = (band: string) => {
    switch (band) {
      case "Strong match": return "bg-green-100 text-green-800";
      case "Good match": return "bg-blue-100 text-blue-800";
      case "Possible": return "bg-yellow-100 text-yellow-800";
      default: return "bg-red-100 text-red-800";
    }
  };

  if (loading) return <div className="p-8 text-center">Loading comparison...</div>;
  if (!data) return <div className="p-8 text-center">Comparison not found</div>;

  const { job, candidates } = data;

  return (
    <div className="p-8 max-w-7xl mx-auto">
      <h1 className="text-3xl font-bold mb-8">Compare Candidates — {job.title}</h1>

      {/* Score Summary Row */}
      <div className="mb-8 overflow-x-auto">
        <table className="min-w-full divide-y divide-gray-200">
          <thead className="bg-gray-50">
            <tr>
              <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Metric</th>
              {candidates.map((c: any, i: number) => (
                <th key={i} className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">
                  <Link href={`/candidates/${c.id}`} className="font-medium hover:underline">
                    {c.candidate.label}
                  </Link>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="bg-white divide-y divide-gray-200">
            <tr>
              <td className="px-4 py-3 font-medium">Overall Score</td>
              {candidates.map((c: any) => (
                <td key={c.id} className="px-4 py-3 text-center font-bold text-2xl">
                  {c.score?.overall ?? "—"}
                </td>
              ))}
            </tr>
            <tr className="bg-gray-50">
              <td className="px-4 py-3 font-medium">JD Match</td>
              {candidates.map((c: any) => (
                <td key={c.id} className="px-4 py-3 text-center font-mono text-blue-600 text-xl">
                  {c.score?.jd_match ? Math.round(c.score.jd_match) : "—"}
                </td>
              ))}
            </tr>
            <tr>
              <td className="px-4 py-3 font-medium">Criteria</td>
              {candidates.map((c: any) => (
                <td key={c.id} className="px-4 py-3 text-center font-mono text-purple-600 text-xl">
                  {c.score?.criteria_score ? Math.round(c.score.criteria_score) : "—"}
                </td>
              ))}
            </tr>
            <tr className="bg-gray-50">
              <td className="px-4 py-3 font-medium">Quality</td>
              {candidates.map((c: any) => (
                <td key={c.id} className="px-4 py-3 text-center font-mono text-indigo-600 text-xl">
                  {c.score?.quality_score ? Math.round(c.score.quality_score) : "—"}
                </td>
              ))}
            </tr>
            <tr>
              <td className="px-4 py-3 font-medium">Band</td>
              {candidates.map((c: any) => (
                <td key={c.id} className="px-4 py-3 text-center">
                  <span className={`inline-block px-2 py-1 rounded-full text-xs font-medium ${getBandColor(c.score?.band || "")}`}>
                    {c.score?.band || "—"}
                  </span>
                </td>
              ))}
            </tr>
            <tr className="bg-gray-50">
              <td className="px-4 py-3 font-medium">Confidence</td>
              {candidates.map((c: any) => (
                <td key={c.id} className="px-4 py-3 text-center">
                  <span className={`inline-block px-2 py-1 rounded text-xs font-medium ${
                    c.score?.confidence === "High" ? "bg-green-100 text-green-800" :
                    c.score?.confidence === "Medium" ? "bg-yellow-100 text-yellow-800" :
                    "bg-red-100 text-red-800"
                  }`}>
                    {c.score?.confidence || "—"}
                  </span>
                </td>
              ))}
            </tr>
            <tr>
              <td className="px-4 py-3 font-medium">Missing Must-Haves</td>
              {candidates.map((c: any) => (
                <td key={c.id} className="px-4 py-3 text-center text-sm">
                  {c.score?.missing_skills?.length ? (
                    <span className="text-red-500">{c.score.missing_skills.slice(0, 3).join(", ")}{c.score.missing_skills.length > 3 ? "…" : ""}</span>
                  ) : (
                    <span className="text-green-500">None</span>
                  )}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>

      {/* Detailed Component Breakdown */}
      <div className="mb-8">
        <h2 className="text-xl font-semibold mb-4">JD Component Breakdown</h2>
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          {candidates.map((c: any, idx: number) => (
            <div key={idx} className="bg-white p-4 rounded-lg shadow border">
              <h3 className="font-semibold mb-3 text-center">{c.candidate.label}</h3>
              {c.score_detail?.breakdown?.jd_components && (
                <div className="space-y-2">
                  {Object.entries(c.score_detail.breakdown.jd_components).map(([key, val]: [string, any]) => (
                    <div key={key} className="flex justify-between text-sm">
                      <span className="capitalize text-gray-600">{key.replace(/_/g, " ")}</span>
                      <span className="font-bold">{val.score !== null ? val.score.toFixed(1) : "N/A"}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Skills Comparison */}
      <div className="mb-8">
        <h2 className="text-xl font-semibold mb-4">Skills Comparison</h2>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Skill</th>
                <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Type</th>
                {candidates.map((c: any, i: number) => (
                  <th key={i} className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">{c.candidate.label}</th>
                ))}
              </tr>
            </thead>
            <tbody className="bg-white divide-y divide-gray-200">
              {job.scoring_profile && [
                ...job.scoring_profile.must_have_skills.map((s: any) => ({ ...s, type: "must" })),
                ...job.scoring_profile.nice_to_have_skills.map((s: any) => ({ ...s, type: "nice" })),
              ].map((skill: any) => (
                <tr key={skill.name}>
                  <td className="px-4 py-3 font-medium">{skill.name}</td>
                  <td className="px-4 py-3">
                    <span className={`px-2 py-0.5 rounded text-xs ${skill.type === "must" ? "bg-red-100 text-red-800" : "bg-blue-100 text-blue-800"}`}>
                      {skill.type === "must" ? "Must" : "Nice"}
                    </span>
                  </td>
                  {candidates.map((c: any) => {
                    const skillEv = c.score_detail?.evidence?.skills?.find((s: any) => s.skill === skill.name);
                    return (
                      <td key={c.id} className="px-4 py-3 text-center">
                        {skillEv && skillEv.status !== "not_shown" ? (
                          <span className={`inline-block px-2 py-1 rounded text-xs ${skillEv.status === "used_in_work" ? "bg-green-100 text-green-800" : "bg-blue-100 text-blue-800"}`}>
                            {skillEv.status.replace("_", " ")}
                          </span>
                        ) : (
                          <span className="text-red-500 text-sm">✗</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Hiring Criteria Comparison */}
      {candidates[0]?.score_detail?.evidence?.criteria && (
        <div className="mb-8">
          <h2 className="text-xl font-semibold mb-4">Hiring Criteria Comparison</h2>
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-gray-200">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Criterion</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Type</th>
                  {candidates.map((c: any, i: number) => (
                    <th key={i} className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">{c.candidate.label}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="bg-white divide-y divide-gray-200">
                {candidates[0].score_detail.evidence.criteria.map((crit: any, i: number) => (
                  <tr key={i}>
                    <td className="px-4 py-3 font-medium text-sm">{crit.text}</td>
                    <td className="px-4 py-3">
                      <span className={`px-2 py-0.5 rounded text-xs ${crit.type === "knockout" ? "bg-purple-100 text-purple-800" : "bg-gray-100 text-gray-800"}`}>
                        {crit.type === "knockout" ? "Knockout" : `Weighted (${crit.importance})`}
                      </span>
                    </td>
                    {candidates.map((c: any) => {
                      const cEv = c.score_detail?.evidence?.criteria?.[i];
                      return (
                        <td key={c.id} className="px-4 py-3 text-center">
                          {cEv && (
                            <>
                              <span className={`inline-block px-2 py-1 rounded text-xs ${cEv.result === "meets" || cEv.result === "pass" ? "bg-green-100 text-green-800" :
                                cEv.result === "partial" ? "bg-yellow-100 text-yellow-800" :
                                cEv.result === "unknown" ? "bg-gray-100 text-gray-800" :
                                "bg-red-100 text-red-800"}`}>
                                {cEv.type === "knockout" ? (cEv.result === "pass" ? "Pass" : cEv.result === "fail" ? "Fail" : "Unknown") : cEv.result}
                              </span>
                              {cEv.evidence_quote && (
                                <div className="mt-1 text-left">
                                  <p className="italic text-xs text-gray-600 bg-gray-50 p-1 rounded">&quot;{cEv.evidence_quote}&quot;</p>
                                </div>
                              )}
                            </>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* AI Summaries */}
      <div className="mb-8">
        <h2 className="text-xl font-semibold mb-4">AI Summaries</h2>
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          {candidates.map((c: any, idx: number) => (
            <div key={idx} className="bg-white p-4 rounded-lg shadow border">
              <h3 className="font-semibold mb-2 text-center">{c.candidate.label}</h3>
              <p className="text-sm text-gray-700">{c.score_detail?.evidence?.summary || "No summary available."}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Interview Focus */}
      <div className="mb-8">
        <h2 className="text-xl font-semibold mb-4">Suggested Interview Focus</h2>
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          {candidates.map((c: any, idx: number) => (
            <div key={idx} className="bg-white p-4 rounded-lg shadow border">
              <h3 className="font-semibold mb-2 text-center">{c.candidate.label}</h3>
              <ul className="list-disc pl-5 text-sm text-gray-700 space-y-1">
                {c.score_detail?.evidence?.interview_focus?.map((q: string, i: number) => (
                  <li key={i}>{q}</li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export default function ComparePage() {
  return (
    <Suspense fallback={<div className="p-8 text-center">Loading comparison...</div>}>
      <CompareContent />
    </Suspense>
  );
}