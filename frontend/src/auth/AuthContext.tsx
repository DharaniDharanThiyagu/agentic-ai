import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { apiClient, setAccessToken } from "../api/client";

export interface AuthUser {
  id: string;
  full_name: string;
  email: string;
  employee_id: string;
  department_id: string | null;
  roles: string[];
  is_active: boolean;
  must_change_password: boolean;
}

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  hasRole: (...roles: string[]) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    async function restore() {
      try {
        const refresh = await apiClient.post("/auth/refresh");
        setAccessToken(refresh.data.access_token);
        const me = await apiClient.get("/auth/me");
        if (active) setUser(me.data);
      } catch {
        setAccessToken(null);
        if (active) setUser(null);
      } finally {
        if (active) setLoading(false);
      }
    }
    restore();
    return () => {
      active = false;
    };
  }, []);

  async function login(email: string, password: string) {
    const { data } = await apiClient.post("/auth/login", { email, password });
    setAccessToken(data.access_token);
    setUser(data.user);
  }

  async function logout() {
    try {
      await apiClient.post("/auth/logout");
    } finally {
      setAccessToken(null);
      setUser(null);
    }
  }

  function hasRole(...roles: string[]) {
    return !!user && (user.roles.includes("admin") || roles.some((role) => user.roles.includes(role)));
  }

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, hasRole }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}
