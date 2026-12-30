import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";

interface RoleBasedRouteProps {
  children: ReactNode;
  roles: string[];
}

export function RoleBasedRoute({ children, roles }: RoleBasedRouteProps) {
  const { user, loading, hasRole } = useAuth();
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 text-slate-300">
        Loading secure session...
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  if (!hasRole(...roles)) return <Navigate to="/unauthorized" replace />;
  return <>{children}</>;
}
