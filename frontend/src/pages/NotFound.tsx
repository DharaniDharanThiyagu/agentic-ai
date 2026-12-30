import { FileQuestion } from "lucide-react";
import { Link } from "react-router-dom";

export function NotFoundPage() {
  return (
    <main className="mx-auto max-w-lg py-20 text-center">
      <FileQuestion className="mx-auto mb-4 h-12 w-12 text-slate-500" />
      <h1 className="text-2xl font-semibold">Page not found</h1>
      <p className="mt-2 text-slate-400">The requested route does not exist.</p>
      <Link
        to="/"
        className="mt-6 inline-block rounded-lg bg-blue-600 px-4 py-2 text-white"
      >
        Return to workspace
      </Link>
    </main>
  );
}
