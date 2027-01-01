import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Navigate, NavLink, Route, Routes, useNavigate } from "react-router-dom";
import { Eye, EyeOff, LogOut, ShieldCheck, Users, Building2 } from "lucide-react";
import { apiClient } from "./api/client";
import { useAuth } from "./hooks/useAuth";
import { ChatWindow } from "./components/ChatWindow";
import { ProtectedRoute } from "./routes/ProtectedRoute";
import { RoleBasedRoute } from "./routes/RoleBasedRoute";
import { UnauthorizedPage } from "./pages/Unauthorized";
import { NotFoundPage } from "./pages/NotFound";
import { bootstrapAdmin, getSetupStatus } from "./api/auth";
import { getApiErrorMessage } from "./utils/apiError";
import type { Department } from "./types/department";
import type { ManagedUser, PaginatedUsers } from "./types/user";
import { FilesPage } from "./pages/Files";

function PageLoading() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-950 text-slate-300">
      Loading secure session...
    </div>
  );
}

function LoginPage() {
  const { login, user } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [setupRequired, setSetupRequired] = useState(false);
  const [bootstrapConfigured, setBootstrapConfigured] = useState(false);
  const [fullName, setFullName] = useState("");
  const [employeeId, setEmployeeId] = useState("");
  const [departmentName, setDepartmentName] = useState("Administration");
  const [bootstrapToken, setBootstrapToken] = useState("");

  useEffect(() => {
    getSetupStatus()
      .then((status) => {
        setSetupRequired(status.needs_setup);
        setBootstrapConfigured(status.bootstrap_configured);
      })
      .catch(() => {
        setSetupRequired(false);
        setBootstrapConfigured(false);
      });
  }, []);

  if (user) return <Navigate to="/" replace />;

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (!email.trim() || !password) {
      setError("Enter your email address and password.");
      return;
    }
    setSubmitting(true);
    try {
      await login(email.trim(), password);
      navigate("/", { replace: true });
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Sign-in failed. Check your credentials."));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleBootstrap(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (!fullName.trim() || !email.trim() || !employeeId.trim() || password.length < 12 || !bootstrapToken.trim()) {
      setError("Complete all setup fields and use a password of at least 12 characters.");
      return;
    }
    setSubmitting(true);
    try {
      await bootstrapAdmin({
        full_name: fullName,
        email,
        employee_id: employeeId,
        password,
        department_name: departmentName,
      }, bootstrapToken);
      setSetupRequired(false);
      setPassword("");
      setBootstrapToken("");
      setError("");
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Initial administrator setup failed."));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-950 px-4">
      <form onSubmit={setupRequired ? handleBootstrap : handleSubmit} className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-7 shadow-2xl">
        <div className="mb-6 flex items-center gap-3">
          <div className="rounded-xl bg-blue-600/20 p-3 text-blue-400"><ShieldCheck /></div>
          <div>
            <h1 className="text-xl font-semibold text-white">Enterprise Agentic AI</h1>
            <p className="text-sm text-slate-400">Secure workspace sign-in</p>
          </div>
        </div>
        {error && <div role="alert" className="mb-4 rounded-lg border border-red-500/40 bg-red-950/40 px-3 py-2 text-sm text-red-300">{error}</div>}
        {setupRequired && (
          <div className="mb-5 rounded-lg border border-amber-500/30 bg-amber-950/30 p-3 text-sm text-amber-200">
            Initial administrator setup is required.
            {!bootstrapConfigured && " The BOOTSTRAP_TOKEN server setting is not configured."}
          </div>
        )}
        {setupRequired && (
          <>
            <label className="mb-2 block text-sm text-slate-300">Full name</label>
            <input value={fullName} onChange={(e) => setFullName(e.target.value)} autoComplete="name" className="mb-4 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-3 text-white outline-none focus:border-blue-500" />
            <label className="mb-2 block text-sm text-slate-300">Employee ID</label>
            <input value={employeeId} onChange={(e) => setEmployeeId(e.target.value)} className="mb-4 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-3 text-white outline-none focus:border-blue-500" />
            <label className="mb-2 block text-sm text-slate-300">Department</label>
            <input value={departmentName} onChange={(e) => setDepartmentName(e.target.value)} className="mb-4 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-3 text-white outline-none focus:border-blue-500" />
            <label className="mb-2 block text-sm text-slate-300">One-time bootstrap token</label>
            <input type="password" value={bootstrapToken} onChange={(e) => setBootstrapToken(e.target.value)} autoComplete="off" className="mb-4 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-3 text-white outline-none focus:border-blue-500" />
          </>
        )}
        <label className="mb-2 block text-sm text-slate-300">Email address</label>
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" className="mb-4 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-3 text-white outline-none focus:border-blue-500" />
        <label className="mb-2 block text-sm text-slate-300">Password</label>
        <div className="relative mb-6">
          <input type={showPassword ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-3 pr-12 text-white outline-none focus:border-blue-500" />
          <button type="button" aria-label={showPassword ? "Hide password" : "Show password"} onClick={() => setShowPassword((value) => !value)} className="absolute right-3 top-3 text-slate-400">
            {showPassword ? <EyeOff size={19} /> : <Eye size={19} />}
          </button>
        </div>
        <button disabled={submitting} className="w-full rounded-lg bg-blue-600 px-4 py-3 font-medium text-white hover:bg-blue-500 disabled:opacity-50">
          {submitting ? (setupRequired ? "Creating administrator..." : "Signing in...") : (setupRequired ? "Create administrator" : "Sign in")}
        </button>
      </form>
    </div>
  );
}

function Layout() {
  const { user, logout } = useAuth();
  const isAdmin = user?.roles.includes("admin") ?? false;
  const isDepartmentManager = user?.roles.includes("department_manager") ?? false;
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 px-5 py-4">
        <div className="mx-auto flex max-w-6xl items-center justify-between">
          <NavLink to="/" className="font-semibold text-white">Enterprise Agentic AI</NavLink>
          <nav className="flex items-center gap-3 text-sm">
            <NavLink to="/" className="rounded px-3 py-2 hover:bg-slate-800">Workspace</NavLink>
            {isDepartmentManager && <NavLink to="/department" className="rounded px-3 py-2 hover:bg-slate-800">Department</NavLink>}
            {isAdmin && <NavLink to="/admin" className="rounded px-3 py-2 hover:bg-slate-800">Admin</NavLink>}
            <NavLink to="/files" className="rounded px-3 py-2 hover:bg-slate-800">Files</NavLink>
            <NavLink to="/profile" className="rounded px-3 py-2 hover:bg-slate-800">{user?.full_name}</NavLink>
            <button onClick={async () => { await logout(); window.location.assign("/login"); }} className="flex items-center gap-1 rounded px-3 py-2 text-slate-300 hover:bg-slate-800"><LogOut size={15} />Logout</button>
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-5 py-6">
        <Routes>
          <Route path="/" element={<Workspace />} />
          <Route path="/files" element={<FilesPage />} />
          <Route
            path="/department/*"
            element={
              <RoleBasedRoute roles={["department_manager"]}>
                <DepartmentDashboard />
              </RoleBasedRoute>
            }
          />
          <Route
            path="/admin/*"
            element={
              <RoleBasedRoute roles={["admin"]}>
                <AdminDashboard />
              </RoleBasedRoute>
            }
          />
          <Route path="/profile" element={<Profile />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </main>
    </div>
  );
}

function Workspace() {
  return (
    <div>
      <h1 className="mb-4 text-xl font-semibold">Workspace</h1>
      <ChatWindow />
    </div>
  );
}

function AdminDashboard() {
  const { hasRole } = useAuth();
  if (!hasRole("admin")) return <Navigate to="/unauthorized" replace />;
  return (
    <Routes>
      <Route path="/" element={<AdminOverview />} />
      <Route path="/users" element={<UserManagement />} />
      <Route path="/departments" element={<DepartmentManagement />} />
      <Route path="/usage" element={<UsageDashboard />} />
    </Routes>
  );
}

function AdminOverview() {
  return (
    <div>
      <h1 className="mb-5 text-2xl font-semibold">Admin Dashboard</h1>
      <div className="grid gap-4 md:grid-cols-3">
        <NavLink to="/admin/users" className="rounded-xl border border-slate-800 bg-slate-900 p-5 hover:border-blue-600"><Users className="mb-3 text-blue-400" /><h2 className="font-semibold">User Management</h2><p className="mt-1 text-sm text-slate-400">Create, edit, activate, reset and assign users.</p></NavLink>
        <NavLink to="/admin/departments" className="rounded-xl border border-slate-800 bg-slate-900 p-5 hover:border-blue-600"><Building2 className="mb-3 text-blue-400" /><h2 className="font-semibold">Department Management</h2><p className="mt-1 text-sm text-slate-400">Manage departments and active user counts.</p></NavLink>
        <NavLink to="/admin/usage" className="rounded-xl border border-slate-800 bg-slate-900 p-5 hover:border-blue-600"><ShieldCheck className="mb-3 text-emerald-400" /><h2 className="font-semibold">Usage Dashboard</h2><p className="mt-1 text-sm text-slate-400">View application usage and token-tracking status.</p></NavLink>
      </div>
    </div>
  );
}

function UsageDashboard() {
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [usage, setUsage] = useState<{
    conversations: number;
    messages: number;
    documents: number;
    active_users: number;
    token_usage: {
      tracked: boolean;
      input_tokens: number;
      output_tokens: number;
      total_tokens: number;
      requests: number;
      available_requests: number;
      unavailable_requests: number;
      rag_answer: { input_tokens: number; output_tokens: number; total_tokens: number; requests: number };
      by_operation: Array<{ operation: string; requests: number; input_tokens: number; output_tokens: number; total_tokens: number }>;
      by_model: Array<{ model: string; input_tokens: number; output_tokens: number; total_tokens: number }>;
      daily: Array<{ date: string; input_tokens: number; output_tokens: number; total_tokens: number }>;
    };
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    apiClient.get("/usage/summary", {
      params: {
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      },
    })
      .then(({ data }) => setUsage(data))
      .catch((err: unknown) => setError(getApiErrorMessage(err, "Unable to load usage summary.")));
  }, [dateFrom, dateTo]);

  return (
    <div>
      <h1 className="mb-5 text-2xl font-semibold">Usage Dashboard</h1>
      {error && <div role="alert" className="mb-4 rounded-lg border border-red-500/40 bg-red-950/40 px-3 py-2 text-sm text-red-300">{error}</div>}
      <div className="mb-5 flex flex-wrap gap-3">
        <label className="text-sm text-slate-400">From
          <input type="date" value={dateFrom} onChange={(event) => setDateFrom(event.target.value)} className="ml-2 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-200" />
        </label>
        <label className="text-sm text-slate-400">To
          <input type="date" value={dateTo} onChange={(event) => setDateTo(event.target.value)} className="ml-2 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-200" />
        </label>
      </div>
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        {[
          ["Conversations", usage?.conversations ?? 0],
          ["Messages", usage?.messages ?? 0],
          ["Documents", usage?.documents ?? 0],
          ["Active users", usage?.active_users ?? 0],
        ].map(([label, value]) => (
          <div key={String(label)} className="rounded-xl border border-slate-800 bg-slate-900 p-5">
            <p className="text-sm text-slate-400">{label}</p>
            <p className="mt-2 text-3xl font-semibold text-white">{String(value)}</p>
          </div>
        ))}
      </div>
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
          <h2 className="font-semibold">Token distribution</h2>
          <div className="mt-5 flex flex-wrap items-center gap-6">
            {(() => {
              const input = usage?.token_usage.input_tokens ?? 0;
              const output = usage?.token_usage.output_tokens ?? 0;
              const total = input + output;
              const inputPercent = total ? (input / total) * 100 : 0;
              return (
                <>
                  <div
                    className="h-36 w-36 rounded-full"
                    style={{
                      background: total
                        ? `conic-gradient(#60a5fa 0 ${inputPercent}%, #34d399 ${inputPercent}% 100%)`
                        : "#334155",
                    }}
                  />
                  <div className="space-y-2 text-sm">
                    <p><span className="mr-2 inline-block h-3 w-3 rounded-sm bg-blue-400" />Input: {input.toLocaleString()}</p>
                    <p><span className="mr-2 inline-block h-3 w-3 rounded-sm bg-emerald-400" />Output: {output.toLocaleString()}</p>
                    <p className="text-slate-400">Requests: {(usage?.token_usage.requests ?? 0).toLocaleString()}</p>
                    <p className="text-slate-400">Usage unavailable: {(usage?.token_usage.unavailable_requests ?? 0).toLocaleString()}</p>
                  </div>
                  <div className="mt-5 grid gap-5 lg:grid-cols-2">
                    <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                      <h2 className="font-semibold">RAG answer usage</h2>
                      <p className="mt-3 text-3xl font-semibold">{(usage?.token_usage.rag_answer.total_tokens ?? 0).toLocaleString()}</p>
                      <p className="mt-1 text-sm text-slate-400">
                        {(usage?.token_usage.rag_answer.requests ?? 0).toLocaleString()} RAG answer calls
                      </p>
                    </div>
                    <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                      <h2 className="font-semibold">Usage by operation</h2>
                      <div className="mt-4 space-y-2">
                        {usage?.token_usage.by_operation.length ? usage.token_usage.by_operation.map((item) => (
                          <div key={item.operation} className="flex items-center justify-between text-sm">
                            <span className="text-slate-300">{item.operation}</span>
                            <span className="text-slate-400">{item.requests.toLocaleString()} calls / {item.total_tokens.toLocaleString()} tokens</span>
                          </div>
                        )) : <p className="text-sm text-slate-500">No model operations recorded yet</p>}
                      </div>
                    </div>
                  </div>
                </>
              );
            })()}
          </div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
          <h2 className="font-semibold">Recent token usage</h2>
          <div className="mt-5 flex h-40 items-end gap-2">
            {usage?.token_usage.daily.length ? usage.token_usage.daily.map((day) => {
              const max = Math.max(...usage.token_usage.daily.map((item) => item.total_tokens), 1);
              const height = Math.max(4, (day.total_tokens / max) * 140);
              return (
                <div key={day.date} className="flex h-full flex-1 flex-col justify-end" title={`${day.date}: ${day.total_tokens} tokens`}>
                  <div className="mx-auto w-full max-w-10 rounded-t bg-violet-500" style={{ height }} />
                  <span className="mt-2 text-center text-[10px] text-slate-500">{day.date.slice(5)}</span>
                </div>
              );
            }) : <p className="m-auto text-sm text-slate-500">No token usage recorded yet</p>}
          </div>
        </div>
      </div>
      <div className="mt-5 rounded-xl border border-slate-800 bg-slate-900 p-5">
        <h2 className="font-semibold">Usage by model</h2>
        <div className="mt-4 space-y-3">
          {usage?.token_usage.by_model.length ? usage.token_usage.by_model.map((item) => {
            const max = Math.max(...usage.token_usage.by_model.map((model) => model.total_tokens), 1);
            return (
              <div key={item.model}>
                <div className="mb-1 flex justify-between text-sm">
                  <span className="text-slate-300">{item.model}</span>
                  <span className="text-slate-400">{item.total_tokens.toLocaleString()} tokens</span>
                </div>
                <div className="h-3 overflow-hidden rounded-full bg-slate-800">
                  <div className="h-full rounded-full bg-gradient-to-r from-blue-500 to-violet-500" style={{ width: `${(item.total_tokens / max) * 100}%` }} />
                </div>
              </div>
            );
          }) : <p className="text-sm text-slate-500">No model usage recorded yet</p>}
        </div>
      </div>
    </div>
  );
}

function UserManagement() {
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<ManagedUser | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [userResponse, departmentResponse] = await Promise.all([
        apiClient.get("/users", { params: { search: search || undefined, page_size: 100 } }),
        apiClient.get("/departments"),
      ]);
      setUsers(userResponse.data.items);
      setDepartments(departmentResponse.data);
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Could not load users."));
    } finally {
      setLoading(false);
    }
  }, [search]);

  useEffect(() => {
    const timeoutId = window.setTimeout(() => {
      void load();
    }, 0);
    return () => window.clearTimeout(timeoutId);
  }, [load]);

  async function toggleStatus(user: ManagedUser) {
    if (!confirm(`${user.is_active ? "Deactivate" : "Activate"} ${user.full_name}?`)) return;
    await apiClient.patch(`/users/${user.id}/status`, null, { params: { is_active: !user.is_active } });
    await load();
  }

  async function removeUser(user: ManagedUser) {
    if (!confirm(`Permanently delete ${user.full_name}?`)) return;
    await apiClient.delete(`/users/${user.id}`);
    await load();
  }

  async function resetPassword(user: ManagedUser) {
    const password = prompt("Enter a new temporary password (12+ characters):");
    if (!password || password.length < 12) return;
    await apiClient.post(`/users/${user.id}/reset-password`, { new_password: password });
    alert("Password reset. The user must change it on next sign-in.");
  }

  return (
    <div>
      <div className="mb-5 flex items-center justify-between">
        <h1 className="text-2xl font-semibold">User Management</h1>
        <button onClick={() => setCreateOpen(true)} className="rounded-lg bg-blue-600 px-4 py-2 text-sm text-white">Create user</button>
      </div>
      <div className="mb-4 flex gap-2">
        <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search name, email or employee ID" className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2" />
        <button onClick={load} className="rounded-lg border border-slate-700 px-4">Search</button>
      </div>
      {error && <div className="mb-4 rounded border border-red-500/40 bg-red-950/40 p-3 text-red-300">{error}</div>}
      {loading ? <PageLoading /> : (
        <div className="overflow-x-auto rounded-xl border border-slate-800">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-900 text-slate-400"><tr><th className="p-3">Name</th><th>Email</th><th>Employee</th><th>Department</th><th>Role</th><th>Status</th><th></th></tr></thead>
            <tbody>{users.map((user) => <tr key={user.id} className="border-t border-slate-800"><td className="p-3">{user.full_name}</td><td>{user.email}</td><td>{user.employee_id}</td><td>{user.department_name ?? "-"}</td><td>{user.roles.join(", ")}</td><td>{user.is_active ? "Active" : "Inactive"}</td><td className="space-x-2 p-3"><button onClick={() => setEditing(user)} className="text-blue-400">Edit</button><button onClick={() => resetPassword(user)} className="text-amber-400">Reset</button><button onClick={() => toggleStatus(user)} className="text-slate-300">{user.is_active ? "Deactivate" : "Activate"}</button><button onClick={() => removeUser(user)} className="text-red-400">Delete</button></td></tr>)}</tbody>
          </table>
          {!users.length && <p className="p-6 text-center text-slate-400">No users found.</p>}
        </div>
      )}
      {createOpen && <UserForm departments={departments} onClose={() => setCreateOpen(false)} onSaved={load} />}
      {editing && <UserForm departments={departments} user={editing} onClose={() => setEditing(null)} onSaved={load} />}
    </div>
  );
}

function UserForm({
  departments,
  user,
  onClose,
  onSaved,
}: {
  departments: Department[];
  user?: ManagedUser;
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [email, setEmail] = useState(user?.email ?? "");
  const [employeeId, setEmployeeId] = useState(user?.employee_id ?? "");
  const [departmentId, setDepartmentId] = useState(user?.department_id ?? departments[0]?.id ?? "");
  const [role, setRole] = useState(user?.roles[0] ?? "employee");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setSaving(true);
    try {
      if (user) {
        await apiClient.patch(`/users/${user.id}`, {
          full_name: fullName,
          email,
          employee_id: employeeId,
          department_id: departmentId,
          role_slug: role,
        });
      } else {
        if (password.length < 12) {
          setError("Temporary password must be at least 12 characters.");
          setSaving(false);
          return;
        }
        await apiClient.post("/users", {
          full_name: fullName,
          email,
          employee_id: employeeId,
          department_id: departmentId,
          role_slug: role,
          temporary_password: password,
          is_active: true,
        });
      }
      await onSaved();
      onClose();
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Could not save the user."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
      <form onSubmit={submit} className="w-full max-w-lg rounded-xl border border-slate-700 bg-slate-900 p-6">
        <h2 className="mb-5 text-xl font-semibold">{user ? "Edit user" : "Create user"}</h2>
        {error && <div className="mb-4 rounded border border-red-500/40 bg-red-950/40 p-3 text-sm text-red-300">{error}</div>}
        <div className="grid gap-4 md:grid-cols-2">
          <label className="text-sm">Full name<input required value={fullName} onChange={(e) => setFullName(e.target.value)} className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2" /></label>
          <label className="text-sm">Email address<input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2" /></label>
          <label className="text-sm">Employee ID<input required value={employeeId} onChange={(e) => setEmployeeId(e.target.value)} className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2" /></label>
          <label className="text-sm">Department<select value={departmentId} onChange={(e) => setDepartmentId(e.target.value)} className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2"><option value="">Select department</option>{departments.filter((department) => department.is_active).map((department) => <option key={department.id} value={department.id}>{department.name}</option>)}</select></label>
          <label className="text-sm">Role<select value={role} onChange={(e) => setRole(e.target.value)} className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2"><option value="employee">Employee</option><option value="department_manager">Department Manager</option><option value="admin">Admin</option></select></label>
          {!user && <label className="text-sm">Temporary password<input required type="password" value={password} onChange={(e) => setPassword(e.target.value)} className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2" /></label>}
        </div>
        <div className="mt-6 flex justify-end gap-2"><button type="button" onClick={onClose} className="rounded border border-slate-700 px-4 py-2">Cancel</button><button disabled={saving} className="rounded bg-blue-600 px-4 py-2">{saving ? "Saving..." : "Save"}</button></div>
      </form>
    </div>
  );
}

function DepartmentManagement() {
  const [departments, setDepartments] = useState<Department[]>([]);
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const response = await apiClient.get("/departments");
      setDepartments(response.data);
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Could not load departments."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timeoutId = window.setTimeout(() => {
      void load();
    }, 0);
    return () => window.clearTimeout(timeoutId);
  }, [load]);

  async function createDepartment(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await apiClient.post("/departments", { name, code, description, is_active: true });
      setName("");
      setCode("");
      setDescription("");
      await load();
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Could not create department."));
    }
  }

  async function toggleDepartment(department: Department) {
    if (!confirm(`${department.is_active ? "Deactivate" : "Activate"} ${department.name}?`)) return;
    await apiClient.patch(`/departments/${department.id}`, { is_active: !department.is_active });
    await load();
  }

  async function removeDepartment(department: Department) {
    if (!confirm(`Delete ${department.name}?`)) return;
    try {
      await apiClient.delete(`/departments/${department.id}`);
      await load();
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Could not delete department."));
    }
  }

  return (
    <div>
      <h1 className="mb-5 text-2xl font-semibold">Department Management</h1>
      {error && <div className="mb-4 rounded border border-red-500/40 bg-red-950/40 p-3 text-red-300">{error}</div>}
      <form onSubmit={createDepartment} className="mb-6 grid gap-3 rounded-xl border border-slate-800 bg-slate-900 p-4 md:grid-cols-[1fr_180px_1fr_auto]">
        <input required placeholder="Department name" value={name} onChange={(e) => setName(e.target.value)} className="rounded border border-slate-700 bg-slate-950 px-3 py-2" />
        <input required placeholder="Code" value={code} onChange={(e) => setCode(e.target.value)} className="rounded border border-slate-700 bg-slate-950 px-3 py-2" />
        <input placeholder="Description" value={description} onChange={(e) => setDescription(e.target.value)} className="rounded border border-slate-700 bg-slate-950 px-3 py-2" />
        <button className="rounded bg-blue-600 px-4 py-2">Create</button>
      </form>
      {loading ? <PageLoading /> : <div className="grid gap-3 md:grid-cols-2">{departments.map((department) => (
        <div key={department.id} className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <div className="flex items-start justify-between"><div><h2 className="font-semibold">{department.name}</h2><p className="text-xs text-slate-400">{department.code}</p></div><span className={department.is_active ? "text-emerald-400" : "text-slate-500"}>{department.is_active ? "Active" : "Inactive"}</span></div>
          <p className="mt-3 text-sm text-slate-400">{department.description || "No description"}</p>
          <p className="mt-2 text-sm">Active users: {department.active_user_count}</p>
          <div className="mt-4 flex gap-3 text-sm"><button onClick={() => toggleDepartment(department)} className="text-blue-400">{department.is_active ? "Deactivate" : "Activate"}</button><button onClick={() => removeDepartment(department)} className="text-red-400">Delete</button></div>
        </div>
      ))}{!departments.length && <p className="text-slate-400">No departments found.</p>}</div>}
    </div>
  );
}

function DepartmentDashboard() {
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    apiClient.get<PaginatedUsers>("/users", { params: { page_size: 100 } })
      .then((response) => setUsers(response.data.items))
      .catch((err: unknown) => setError(getApiErrorMessage(err, "Could not load department users.")));
  }, []);
  return (
    <div>
      <h1 className="mb-5 text-2xl font-semibold">Department Dashboard</h1>
      {error && <div className="mb-4 rounded border border-red-500/40 bg-red-950/40 p-3 text-red-300">{error}</div>}
      <div className="rounded-xl border border-slate-800"><table className="w-full text-left text-sm"><thead className="bg-slate-900 text-slate-400"><tr><th className="p-3">Name</th><th>Email</th><th>Employee ID</th><th>Role</th><th>Status</th></tr></thead><tbody>{users.map((user) => <tr key={user.id} className="border-t border-slate-800"><td className="p-3">{user.full_name}</td><td>{user.email}</td><td>{user.employee_id}</td><td>{user.roles.join(", ")}</td><td>{user.is_active ? "Active" : "Inactive"}</td></tr>)}</tbody></table>{!users.length && <p className="p-6 text-center text-slate-400">No department users found.</p>}</div>
    </div>
  );
}

function Profile() {
  const { user } = useAuth();
  if (!user) return null;
  return (
    <div className="max-w-xl rounded-xl border border-slate-800 bg-slate-900 p-6">
      <h1 className="mb-5 text-2xl font-semibold">My Profile</h1>
      <dl className="grid grid-cols-[140px_1fr] gap-3 text-sm"><dt className="text-slate-400">Name</dt><dd>{user.full_name}</dd><dt className="text-slate-400">Email</dt><dd>{user.email}</dd><dt className="text-slate-400">Employee ID</dt><dd>{user.employee_id}</dd><dt className="text-slate-400">Roles</dt><dd>{user.roles.join(", ")}</dd><dt className="text-slate-400">Account</dt><dd>{user.is_active ? "Active" : "Inactive"}</dd></dl>
    </div>
  );
}

function App() {
  const { loading } = useAuth();
  if (loading) return <PageLoading />;
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/unauthorized"
        element={
          <ProtectedRoute>
            <UnauthorizedPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/*"
        element={
          <ProtectedRoute>
            <Layout />
          </ProtectedRoute>
        }
      />
    </Routes>
  );
}

export default App;
