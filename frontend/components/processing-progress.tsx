"use client";

import { useEffect, useState } from "react";
import { fetcher } from "@/lib/api";

export default function ProcessingProgress({ jobId }: { jobId: string }) {
  const [status, setStatus] = useState<any>(null);

  useEffect(() => {
    const fetchStatus = async () => {
      try {
        const data = await fetcher(`/processing/status?job_id=${jobId}`);
        setStatus(data);
      } catch (err) {
        console.error("Error fetching status", err);
      }
    };

    fetchStatus();
    const interval = setInterval(fetchStatus, 2000);
    return () => clearInterval(interval);
  }, [jobId]);

  if (!status || !status.in_progress) return null;

  const percentage = status.total > 0 ? (status.done / status.total) * 100 : 0;

  return (
    <div className="mt-4 p-4 border rounded bg-blue-50">
      <h3 className="text-sm font-medium mb-2">Processing CVs ({Math.round(percentage)}%)</h3>
      <div className="w-full bg-gray-200 rounded-full h-2.5">
        <div className="bg-blue-600 h-2.5 rounded-full" style={{ width: `${percentage}%` }}></div>
      </div>
      <p className="text-xs mt-1 text-gray-600">
        {status.done} of {status.total} processed ({status.failed} failed)
      </p>
    </div>
  );
}
