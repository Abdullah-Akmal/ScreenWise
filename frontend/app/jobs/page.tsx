"use client";

import { useEffect, useState, Suspense } from "react";
import { fetcher } from "@/lib/api";
import Link from "next/link";

interface Job {
  id: string;
  title: string;
  status: string;
  apply_url: string;
  counts: { received: number; shortlisted: number; interviews: number };
}

function JobsContent() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetcher("/jobs")
      .then(setJobs)
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div>Loading jobs...</div>;

  return (
    <div className="p-8">
      <div className="flex justify-between items-center mb-6">
        <h1 className="text-2xl font-bold">Jobs</h1>
        <Link href="/jobs/new" className="bg-blue-600 text-white px-4 py-2 rounded">
          Create Job
        </Link>
      </div>
      <div className="grid gap-4">
        {jobs.map((job) => (
          <div key={job.id} className="border p-4 rounded shadow-sm flex justify-between items-center">
            <div>
              <h2 className="font-semibold">{job.title}</h2>
              <p className="text-sm text-gray-500">Status: {job.status}</p>
            </div>
            <div className="text-right">
              <p className="text-sm">Received: {job.counts.received}</p>
              <p className="text-sm">Shortlisted: {job.counts.shortlisted}</p>
              <Link href={`/jobs/${job.id}`} className="text-blue-600 hover:underline">
                View Details
              </Link>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function JobsPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center">Loading jobs...</div>}>
      <JobsContent />
    </Suspense>
  );
}
