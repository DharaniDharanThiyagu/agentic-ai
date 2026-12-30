import { ShieldCheck } from "lucide-react";

export function UnauthorizedPage() {
  return (
    <main className="mx-auto max-w-lg py-20 text-center">
      <ShieldCheck className="mx-auto mb-4 text-red-400" />
      <h1 className="text-2xl font-semibold">Access denied</h1>
      <p className="mt-2 text-slate-400">
        You do not have permission to view this page.
      </p>
    </main>
  );
}
