"use client";

import { useEffect, useState, Suspense } from "react";
import { useParams, useRouter } from "next/navigation";
import { fetcher } from "@/lib/api";

function CandidateDetailContent() {
  const { id } = useParams();
  const router = useRouter();
  const [app, setApp] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState<string | null>(null);
  const [interviewTypes, setInterviewTypes] = useState<any[]>([]);
  const [selectedInterviewType, setSelectedInterviewType] = useState("");
  const [inviteError, setInviteError] = useState("");

  useEffect(() => {
    if (id) {
      fetcher(`/applications/${id}`)
        .then(setApp)
        .finally(() => setLoading(false));
    }
  }, [id]);

  useEffect(() => {
    fetcher("/interview-types")
      .then(setInterviewTypes)
      .catch(() => setInterviewTypes([]));
  }, []);

  // ... rest of component

  const handleStageChange = async (stage: string) => {
    setActionLoading("stage");
    try {
      await fetcher(`/applications/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ stage }),
      });
      router.refresh();
    } catch (err) {
      alert((err as Error).message);
    } finally {
      setActionLoading(null);
    }
  };

  const handleKnockoutOverride = async (override: boolean) => {
    setActionLoading("override");
    try {
      await fetcher(`/applications/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ knockout_override: override }),
      });
      router.refresh();
    } catch (err) {
      alert((err as Error).message);
    } finally {
      setActionLoading(null);
    }
  };

  const handleInvite = async () => {
    if (!selectedInterviewType) return;
    setActionLoading("invite");
    setInviteError("");
    try {
      await fetcher(`/applications/${id}/invite`, {
        method: "POST",
        body: JSON.stringify({ interview_type_id: selectedInterviewType }),
      });
      const refreshed = await fetcher(`/applications/${id}`);
      setApp(refreshed);
    } catch (err) {
      setInviteError((err as Error).message);
    } finally {
      setActionLoading(null);
    }
  };

  if (loading) return <div className="p-8 text-center">Loading candidate details...</div>;
  if (!app) return <div className="p-8 text-center">Candidate not found</div>;

  const { candidate, score, score_detail, profile, cv, job, interviews, invite } = app;

  const getBandColor = (band: string) => {
    switch (band) {
      case "Strong match": return "bg-green-100 text-green-800";
      case "Good match": return "bg-blue-100 text-blue-800";
      case "Possible": return "bg-yellow-100 text-yellow-800";
      default: return "bg-red-100 text-red-800";
    }
  };

  return (
    <div className="p-8 max-w-6xl mx-auto">
      {/* Header */}
      <div className="mb-8 flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold">{candidate.name || "Candidate"}</h1>
          <p className="text-gray-500">{candidate.email || "No email"}</p>
          <p className="text-sm text-gray-400">{job?.title || "Unknown Job"}</p>
        </div>
        <div className="flex items-center gap-4">
          <span className={`inline-block px-3 py-1 rounded-full text-sm font-medium ${getBandColor(score?.band || "")}`}>
            {score?.band || "Unscored"}
          </span>
          {score?.demo && <span className="text-xs bg-gray-100 text-gray-600 px-2 py-1 rounded">demo</span>}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
        {/* Left Column: Scores & Evidence */}
        <div className="space-y-6">
          {/* Score Cards */}
          <div className="bg-white p-6 rounded-lg shadow border">
            <h2 className="text-xl font-semibold mb-4">Score Breakdown</h2>
            <div className="grid grid-cols-3 gap-4 mb-6 text-center">
              <div className="p-4 bg-blue-50 rounded-lg">
                <p className="text-xs text-gray-500 uppercase tracking-wide">JD Match</p>
                <p className="text-3xl font-bold text-blue-600">{score?.jd_match ? Math.round(score.jd_match) : "—"}</p>
              </div>
              <div className="p-4 bg-purple-50 rounded-lg">
                <p className="text-xs text-gray-500 uppercase tracking-wide">Criteria</p>
                <p className="text-3xl font-bold text-purple-600">{score?.criteria_score ? Math.round(score.criteria_score) : "—"}</p>
              </div>
              <div className="p-4 bg-indigo-50 rounded-lg">
                <p className="text-xs text-gray-500 uppercase tracking-wide">Quality</p>
                <p className="text-3xl font-bold text-indigo-600">{score?.quality_score ? Math.round(score.quality_score) : "—"}</p>
              </div>
            </div>

            {/* JD Components */}
            {score_detail?.breakdown && (
              <div className="space-y-4">
                <h3 className="font-semibold text-sm text-gray-500 uppercase tracking-wide">JD Components</h3>
                <div className="grid gap-3">
                  {Object.entries(score_detail.breakdown.jd_components).map(([key, val]: [string, any]) => (
                    <div key={key} className="p-3 bg-gray-50 rounded flex justify-between items-center">
                      <span className="capitalize text-sm">{key.replace(/_/g, " ")}</span>
                      <div className="text-right">
                        <span className="font-bold text-lg">{val.score !== null ? val.score.toFixed(1) : "N/A"}</span>
                        <span className="text-gray-400 text-xs ml-2">({val.detail})</span>
                      </div>
                    </div>
                  ))}
                </div>

                <h3 className="font-semibold text-sm text-gray-500 uppercase tracking-wide pt-2">Quality Components</h3>
                <div className="grid gap-3">
                  {Object.entries(score_detail.breakdown.quality_components).map(([key, val]: [string, any]) => (
                    <div key={key} className="p-3 bg-gray-50 rounded flex justify-between items-center">
                      <span className="capitalize text-sm">{key}</span>
                      <div className="text-right">
                        <span className="font-bold text-lg">{val.score !== null ? val.score.toFixed(1) : "N/A"}</span>
                        <span className="text-gray-400 text-xs ml-2">(rating: {val.rating}/4)</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Weights */}
            {score_detail?.breakdown && (
              <div className="pt-4 border-t">
                <h3 className="font-semibold text-sm text-gray-500 uppercase tracking-wide mb-2">Weights</h3>
                <div className="flex gap-4 text-sm">
                  <span>JD: {(score_detail.breakdown.weights?.jd * 100).toFixed(0)}%</span>
                  <span>Criteria: {(score_detail.breakdown.weights?.criteria * 100).toFixed(0)}%</span>
                  <span>Quality: {(score_detail.breakdown.weights?.quality * 100).toFixed(0)}%</span>
                </div>
              </div>
            )}
          </div>

          {/* Evidence & Quotes */}
          <div className="bg-white p-6 rounded-lg shadow border">
            <h2 className="text-xl font-semibold mb-4">Evidence & Quotes</h2>
            {score_detail?.evidence?.skills && (
              <div className="space-y-3">
                <h3 className="font-semibold text-sm text-gray-500 uppercase tracking-wide mb-2">Skills</h3>
                {score_detail.evidence.skills
                  .filter((s: any) => s.status !== "not_shown")
                  .map((skill: any, i: number) => (
                    <div key={i} className="p-3 bg-gray-50 rounded">
                      <div className="flex justify-between items-start">
                        <div>
                          <span className="font-semibold">{skill.skill}</span>
                          <span className={`ml-2 px-2 py-0.5 rounded text-xs ${
                            skill.status === "used_in_work" ? "bg-green-100 text-green-800" :
                            "bg-blue-100 text-blue-800"
                          }`}>
                            {skill.status.replace("_", " ")}
                          </span>
                        </div>
                        {skill.evidence && (
                          <span className="text-gray-500 text-xs">&quot;...&quot;</span>
                        )}
                      </div>
                      {skill.evidence && (
                        <p className="italic mt-2 text-sm text-gray-700 bg-white p-2 rounded border">&quot;{skill.evidence}&quot;</p>
                      )}
                    </div>
                  ))}
                {score_detail.evidence.skills.filter((s: any) => s.status === "not_shown").length > 0 && (
                  <div className="p-3 bg-red-50 rounded border border-red-200">
                    <p className="font-semibold text-red-700 text-sm">Missing Must-Have Skills:</p>
                    <p className="text-sm text-red-600 mt-1">
                      {score_detail.evidence.skills
                        .filter((s: any) => s.status === "not_shown" && s.type === "must")
                        .map((s: any) => s.skill)
                        .join(", ")}
                    </p>
                  </div>
                )}
              </div>
            )}

            {score_detail?.evidence?.criteria && (
              <div className="mt-6 space-y-3">
                <h3 className="font-semibold text-sm text-gray-500 uppercase tracking-wide mb-2">Hiring Criteria</h3>
                {score_detail.evidence.criteria.map((c: any, i: number) => (
                  <div key={i} className="p-3 bg-gray-50 rounded">
                    <div className="flex justify-between items-start mb-1">
                      <span className="font-medium text-sm">{c.text}</span>
                      <span className={`px-2 py-0.5 rounded text-xs ${
                        c.result === "meets" || c.result === "pass" ? "bg-green-100 text-green-800" :
                        c.result === "partial" ? "bg-yellow-100 text-yellow-800" :
                        c.result === "unknown" ? "bg-gray-100 text-gray-800" :
                        "bg-red-100 text-red-800"
                      }`}>
                        {c.type === "knockout" ? (c.result === "pass" ? "Pass" : c.result === "fail" ? "Fail" : "Unknown") : c.result}
                      </span>
                    </div>
                    {c.evidence_quote && (
                      <p className="italic text-sm text-gray-700 bg-white p-2 rounded border">&quot;{c.evidence_quote}&quot;</p>
                    )}
                    {c.type === "knockout" && c.result === "fail" && (
                      <span className="text-red-600 text-xs">⚠ Knockout failed — overall capped at 40</span>
                    )}
                    {c.result === "unknown" && (
                      <span className="text-gray-600 text-xs">⚠ Verify — CV doesn&apos;t mention this requirement</span>
                    )}
                  </div>
                ))}
              </div>
            )}

            {score_detail?.evidence?.responsibilities && (
              <div className="mt-6 space-y-3">
                <h3 className="font-semibold text-sm text-gray-500 uppercase tracking-wide mb-2">Responsibilities</h3>
                {score_detail.evidence.responsibilities.map((r: any, i: number) => (
                  <div key={i} className="p-3 bg-gray-50 rounded">
                    <div className="flex justify-between items-start mb-1">
                      <span className="font-medium text-sm">#{r.index + 1}: {r.text || "N/A"}</span>
                      <span className={`px-2 py-0.5 rounded text-xs ${r.rating > 0 ? "bg-green-100 text-green-800" : "bg-gray-100 text-gray-800"}`}>
                        Rating: {r.rating}/4
                      </span>
                    </div>
                    {r.evidence && (
                      <p className="italic text-sm text-gray-700 bg-white p-2 rounded border">&quot;{r.evidence}&quot;</p>
                    )}
                  </div>
                ))}
                {score_detail.evidence.responsibility_reason && (
                  <p className="text-sm text-gray-600">{score_detail.evidence.responsibility_reason}</p>
                )}
              </div>
            )}

            {score_detail?.evidence?.education && (
              <div className="mt-6 p-3 bg-gray-50 rounded">
                <h3 className="font-semibold text-sm text-gray-500 uppercase tracking-wide mb-1">Education</h3>
                <p className="capitalize text-sm">{score_detail.evidence.education.match.replace("_", " ")}</p>
                {score_detail.evidence.education.evidence && (
                  <p className="italic text-sm text-gray-700 mt-1 bg-white p-2 rounded border">&quot;{score_detail.evidence.education.evidence}&quot;</p>
                )}
              </div>
            )}

            {score_detail?.evidence?.seniority_match && (
              <div className="mt-6 p-3 bg-gray-50 rounded">
                <h3 className="font-semibold text-sm text-gray-500 uppercase tracking-wide mb-1">Seniority Match</h3>
                <p className="capitalize text-sm">{score_detail.evidence.seniority_match.replace("_", " ")}</p>
              </div>
            )}
          </div>

          {/* AI Summary & Interview Focus */}
          <div className="bg-white p-6 rounded-lg shadow border">
            <h2 className="text-xl font-semibold mb-4">AI Summary</h2>
            <p className="text-sm text-gray-700 mb-4">{score_detail?.evidence?.summary || "No summary available."}</p>

            {score_detail?.evidence?.interview_focus?.length && (
              <div>
                <h3 className="font-semibold text-sm text-gray-500 uppercase tracking-wide mb-2">Suggested Interview Questions</h3>
                <ul className="list-disc pl-5 text-sm text-gray-700 space-y-1">
                  {score_detail.evidence.interview_focus.map((q: string, i: number) => (
                    <li key={i}>{q}</li>
                  ))}
                </ul>
              </div>
            )}

            {score_detail?.evidence?.red_flags?.length && (
              <div className="mt-4">
                <h3 className="font-semibold text-sm text-red-600 uppercase tracking-wide mb-2">⚠ Red Flags</h3>
                <ul className="list-disc pl-5 text-sm text-red-700 space-y-1">
                  {score_detail.evidence.red_flags.map((f: string, i: number) => (
                    <li key={i}>{f}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          {/* Actions */}
          <div className="flex flex-wrap gap-3">
            <button
              onClick={() => handleStageChange("shortlisted")}
              disabled={actionLoading === "stage"}
              className="bg-green-600 text-white px-4 py-2 rounded hover:bg-green-700 disabled:opacity-50"
            >
              {actionLoading === "stage" ? "Shortlisting..." : "Shortlist"}
            </button>
            <button
              onClick={() => handleStageChange("rejected")}
              disabled={actionLoading === "stage"}
              className="bg-red-600 text-white px-4 py-2 rounded hover:bg-red-700 disabled:opacity-50"
            >
              {actionLoading === "stage" ? "Rejecting..." : "Reject"}
            </button>
            <button
              onClick={() => handleStageChange("hold")}
              disabled={actionLoading === "stage"}
              className="bg-yellow-600 text-white px-4 py-2 rounded hover:bg-yellow-700 disabled:opacity-50"
            >
              {actionLoading === "stage" ? "Holding..." : "Hold"}
            </button>
            {score?.knockout_failed && (
              <button
                onClick={() => handleKnockoutOverride(!app.knockout_override)}
                disabled={actionLoading === "override"}
                className={`px-4 py-2 rounded ${app.knockout_override ? "bg-amber-600 text-white" : "bg-gray-300 text-gray-800"} hover:opacity-80 disabled:opacity-50`}
              >
                {actionLoading === "override" ? "Updating..." : app.knockout_override ? "Remove Override" : "Override Knockout"}
              </button>
            )}
          </div>

          <div className="rounded-lg border bg-white p-6 shadow">
            <h2 className="mb-3 text-xl font-semibold">Interview scheduling</h2>
            {interviews?.length > 0 && (
              <div className="mb-4 space-y-2 text-sm">
                {interviews.map((interview: any) => (
                  <div key={interview.id} className="rounded bg-gray-50 p-3">
                    <p className="font-medium">{interview.type} · {interview.status}</p>
                    <p>{new Date(interview.start_at).toLocaleString()}</p>
                    {interview.meet_link && (
                      <a className="text-blue-700 underline" href={interview.meet_link} target="_blank" rel="noreferrer">
                        Join meeting
                      </a>
                    )}
                  </div>
                ))}
              </div>
            )}
            {invite?.url && (
              <p className="mb-3 break-all text-sm text-gray-600">
                Booking link: <a className="text-blue-700 underline" href={invite.url}>{invite.url}</a>
              </p>
            )}
            {inviteError && <p className="mb-3 text-sm text-red-700">{inviteError}</p>}
            <div className="flex flex-wrap gap-3">
              <select
                className="rounded border px-3 py-2 text-sm"
                value={selectedInterviewType}
                onChange={(event) => setSelectedInterviewType(event.target.value)}
              >
                <option value="">Select interview type</option>
                {interviewTypes.map((type) => (
                  <option key={type.id} value={type.id}>{type.name} ({type.duration_min} min)</option>
                ))}
              </select>
              <button
                className="rounded bg-blue-600 px-4 py-2 text-white disabled:opacity-50"
                disabled={!selectedInterviewType || actionLoading === "invite" || app.stage === "rejected"}
                onClick={handleInvite}
              >
                {actionLoading === "invite" ? "Sending..." : invite?.url ? "Send new booking link" : "Invite to interview"}
              </button>
            </div>
          </div>
        </div>

        {/* Right Column: CV & Profile */}
        <div className="space-y-6">
          {/* Extracted Profile */}
          <div className="bg-white p-6 rounded-lg shadow border">
            <h2 className="text-xl font-semibold mb-4">Extracted Profile</h2>
            <div className="text-sm space-y-6">
              <div>
                <h3 className="font-medium text-gray-500 mb-2">Work History</h3>
                {profile?.work_history?.length ? (
                  profile.work_history.map((job: any, i: number) => (
                    <div key={i} className="mb-4 p-3 bg-gray-50 rounded">
                      <p className="font-medium">{job.title || "Unknown Role"}</p>
                      <p className="text-sm text-gray-600">{job.company || "Unknown Company"}</p>
                      <p className="text-xs text-gray-500">{job.start || "?"} to {job.end || "?"}</p>
                      {job.bullets?.length && (
                        <ul className="list-disc pl-5 mt-2 text-xs text-gray-700 space-y-1">
                          {job.bullets.map((b: string, j: number) => (
                            <li key={j}>{b}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                  ))
                ) : (
                  <p className="text-gray-500 text-sm">No work history extracted.</p>
                )}
              </div>

              <div>
                <h3 className="font-medium text-gray-500 mb-2">Skills</h3>
                <div className="flex flex-wrap gap-2">
                  {profile?.skills?.map((skill: string, i: number) => (
                    <span key={i} className="bg-blue-50 text-blue-700 px-2 py-1 rounded text-xs">{skill}</span>
                  ))}
                </div>
              </div>

              {profile?.education?.length && (
                <div>
                  <h3 className="font-medium text-gray-500 mb-2">Education</h3>
                  {profile.education.map((edu: any, i: number) => (
                    <div key={i} className="text-sm">
                      <p>{edu.degree || "Degree"} {edu.field ? `in ${edu.field}` : ""}</p>
                      <p className="text-gray-500">{edu.institution || ""} {edu.year ? `(${edu.year})` : ""}</p>
                    </div>
                  ))}
                </div>
              )}

              {profile?.projects?.length && (
                <div>
                  <h3 className="font-medium text-gray-500 mb-2">Projects</h3>
                  {profile.projects.map((proj: any, i: number) => (
                    <div key={i} className="mb-2 p-3 bg-gray-50 rounded">
                      <p className="font-medium">{proj.name}</p>
                      {proj.description && <p className="text-xs text-gray-600">{proj.description}</p>}
                      {proj.skills?.length && (
                        <div className="flex flex-wrap gap-1 mt-1">
                          {proj.skills.map((s: string, j: number) => (
                            <span key={j} className="bg-gray-200 text-gray-700 px-1.5 py-0.5 rounded text-xs">{s}</span>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* CV Content */}
          <div className="bg-white p-6 rounded-lg shadow border h-[600px] overflow-y-auto">
            <h2 className="text-xl font-semibold mb-4">CV Content (Anonymised)</h2>
            <pre className="text-sm whitespace-pre-wrap text-gray-700 font-mono bg-gray-50 p-4 rounded">
              {cv?.text || "No text extracted."}
            </pre>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function CandidateDetailPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center">Loading candidate details...</div>}>
      <CandidateDetailContent />
    </Suspense>
  );
}