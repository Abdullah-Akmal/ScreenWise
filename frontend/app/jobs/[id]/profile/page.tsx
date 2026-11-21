"use client";

import { Suspense, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { fetcher } from "@/lib/api";

function EditProfileContent() {
  const { id } = useParams();
  const router = useRouter();
  const [job, setJob] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [profile, setProfile] = useState<any>(null);

  useEffect(() => {
    if (id) {
      fetcher(`/jobs/${id}`)
        .then((data) => {
          setJob(data);
          setProfile(data.scoring_profile || {});
        })
        .finally(() => setLoading(false));
    }
  }, [id]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await fetcher(`/jobs/${id}/profile`, {
      method: "PUT",
      body: JSON.stringify({ scoring_profile: profile }),
    });
    router.push(`/jobs/${id}`);
  };

  if (loading) return <div>Loading...</div>;

  return (
    <div className="p-8">
      <h1 className="text-2xl font-bold mb-4">Edit Scoring Profile: {job?.title}</h1>
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="block text-sm font-medium">Job Title</label>
          <input
            type="text"
            value={profile.title || ""}
            onChange={(e) => setProfile({ ...profile, title: e.target.value })}
            className="w-full border p-2 rounded"
          />
        </div>
        {/* ... add more fields for skills, min_years, etc. ... */}
        <button type="submit" className="bg-blue-600 text-white px-4 py-2 rounded">
          Save Profile
        </button>
      </form>
    </div>
  );
}

export default function EditProfilePage() {
  return (
    <Suspense fallback={<div className="p-8">Loading...</div>}>
      <EditProfileContent />
    </Suspense>
  );
}
