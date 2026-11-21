"use client";

import { useState } from "react";
import { fetcher } from "@/lib/api";

export default function CvUploader({ jobId }: { jobId: string }) {
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files?.length) return;

    setLoading(true);
    setMessage("Uploading...");

    const formData = new FormData();
    for (const file of Array.from(e.target.files)) {
      formData.append("files", file);
    }

    try {
      const result = await fetcher(`/jobs/${jobId}/cvs`, {
        method: "POST",
        body: formData, // NOTE: fetcher assumes JSON, this needs adjustment
      });
      setMessage(`Successfully queued ${result.queued} CVs.`);
    } catch (err: any) {
      setMessage(`Error: ${err.message}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="border p-4 rounded mt-4">
      <label className="block text-sm font-medium mb-2">Upload CVs</label>
      <input
        type="file"
        multiple
        accept=".pdf,.docx,.zip"
        onChange={handleUpload}
        disabled={loading}
        className="block w-full text-sm text-gray-500 file:mr-4 file:py-2 file:px-4 file:rounded file:border-0 file:text-sm file:font-semibold file:bg-blue-50 file:text-blue-700 hover:file:bg-blue-100"
      />
      {message && <p className="mt-2 text-sm">{message}</p>}
    </div>
  );
}
