import { useQuery } from "@tanstack/react-query";
import { fetchHealth } from "./api/chat";
import { ChatWindow } from "./components/ChatWindow";

function App() {
  const { data: health, isError } = useQuery({
    queryKey: ["health"],
    queryFn: fetchHealth,
    refetchInterval: 30000,
  });

  return (
    <div className="min-h-screen bg-[#0b0d14] text-slate-100">
      <header className="border-b border-slate-800/80 bg-slate-950/60 px-6 py-4">
        <div className="mx-auto flex max-w-5xl items-center justify-between">
          <div>
            <h1 className="text-lg font-semibold tracking-tight">
              Enterprise Agentic AI
            </h1>
            <p className="text-xs text-slate-400">
              Knowledge & Automation Platform
            </p>
          </div>

          <div
            className={`flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${
              health?.status === "ok"
                ? "border-emerald-500/30 bg-emerald-950/40 text-emerald-300"
                : isError
                ? "border-red-500/30 bg-red-950/40 text-red-300"
                : "border-slate-700 bg-slate-900 text-slate-400"
            }`}
          >
            <span
              className={`h-2 w-2 rounded-full ${
                health?.status === "ok"
                  ? "bg-emerald-400"
                  : isError
                  ? "bg-red-400"
                  : "bg-slate-500"
              }`}
            />
            {health?.status === "ok"
              ? `API Connected (${health.environment})`
              : isError
              ? "API Offline"
              : "Checking API..."}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-6 py-6">
        <ChatWindow />
      </main>
    </div>
  );
}

export default App;