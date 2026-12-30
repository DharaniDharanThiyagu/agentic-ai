import { useEffect, useState, type ReactNode } from "react";
import { setAccessToken } from "../api/client";
import {
  getCurrentUser,
  login as loginRequest,
  logout as logoutRequest,
  refreshToken,
} from "../api/auth";
import type { AuthUser } from "../types/auth";
import { AuthContext } from "./context";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    async function restore() {
      if (window.location.pathname === "/login") {
        if (active) {
          setUser(null);
          setLoading(false);
        }
        return;
      }
      try {
        const refresh = await refreshToken();
        setAccessToken(refresh.access_token);
        const me = await getCurrentUser();
        if (active) setUser(me);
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
    const data = await loginRequest({ email, password });
    setAccessToken(data.access_token);
    setUser(data.user);
  }

  async function logout() {
    try {
      await logoutRequest();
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
