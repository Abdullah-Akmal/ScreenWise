"use client";

import { useEffect, useState, Suspense } from "react";
import { useParams } from "next/navigation";
import { fetcher } from "@/lib/api";
import CvUploader from "@/components/cv-uploader";
import ProcessingProgress from "@/components/processing-progress";

function JobDetailContent() {
  const { id } = useParams();
  const [job, setJob] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (id) {
      fetcher(`/jobs/${id}`)
        .then(setJob)
        .finally(() => setLoading(false));
    }
  }, [id]);

  if (loading) return <div>Loading...</div>;
  if (!job) return <div>Job not found</div>;

  return (
    <div className="p-8">
      <h1 className="text-2xl font-bold">{job.title}</h1>
      <p className="text-gray-500">Status: {job.status}</p>
      <div className="mt-6 border p-4 rounded">
        <h2 className="font-semibold mb-2">Job Description</h2>
        <pre className="whitespace-pre-wrap text-sm">{job.jd_text}</pre>
      </div>
      <div className="mt-6">
        <h2 className="font-semibold mb-2">Actions</h2>
        {!job.scoring_profile && (
          <button
            onClick={() => fetcher(`/jobs/${id}/parse-jd`, { method: "POST" }).then(() => window.location.reload())}
            className="bg-green-600 text-white px-4 py-2 rounded"
          >
            Parse JD Requirements
          </button>
        )}
        {job.scoring_profile && (
          <>
            <CvUploader jobId={id as string} />
            <ProcessingProgress jobId={id as string} />
          </>
        )}
      </div>
    </div>
  );
}

export default function JobDetailPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center">Loading...</div>}>
      <JobDetailContent />
    </Suspense>
  );
}
