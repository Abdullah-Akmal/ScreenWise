
const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export async function fetcher(path: string, options: RequestInit = {}) {
  const isFormData = options.body instanceof FormData;
  const headers = { ...options.headers } as Record<string, string>;

  if (!isFormData && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    const error = await res.json().catch(() => ({ detail: "An error occurred" }));
    throw new Error(error.detail || "An error occurred");
  }

  return res.json();
}
