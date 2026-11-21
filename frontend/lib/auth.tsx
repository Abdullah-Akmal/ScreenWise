import { useState, createContext, useContext, useEffect } from "react";
import { fetcher } from "@/lib/api";

const AuthContext = createContext<{ user: any; org: any; loading: boolean } | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState(null);
  const [org, setOrg] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetcher("/auth/me")
      .then((data) => {
        setUser(data.user);
        setOrg(data.org);
      })
      .catch(() => setUser(null))
      .finally(() => setLoading(false));
  }, []);

  return <AuthContext.Provider value={{ user, org, loading }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within an AuthProvider");
  return context;
}
