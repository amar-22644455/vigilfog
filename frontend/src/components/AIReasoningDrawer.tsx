import { useState } from "react";
import { Bot, ChevronDown, ChevronRight, Cpu, Send, Sparkles, Terminal, X } from "lucide-react";
import { askAdvisor } from "../api/client";
import type { AIAdvisory, AnalyzedRoute, ToolTraceEntry } from "../types";

interface AIReasoningDrawerProps {
  open: boolean;
  onClose: () => void;
  advisory: AIAdvisory | null;
  routes: AnalyzedRoute[];
  offsetMinutes: number;
}

const QUICK_CHIPS = [
  "When will Yamuna fog clear?",
  "Explain safe speed drop",
];

function ToolTraceItem({ entry, routes }: { entry: ToolTraceEntry; routes: AnalyzedRoute[] }) {
  const [expanded, setExpanded] = useState(true);
  const routeName = (id: unknown) => routes.find((route) => route.route_id === id)?.name.replace(/\s*\([^)]*\)\s*$/, "") ?? String(id ?? "");
  const args = { ...entry.args };
  delete args.geohash_count;
  if ("route_id" in args) {
    args.route_name = routeName(args.route_id);
    delete args.route_id;
  }
  if (Array.isArray(args.candidate_routes)) {
    args.candidate_routes = args.candidate_routes.map(routeName);
  }
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-2.5 text-xs">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between gap-2 text-left"
      >
        <div className="flex items-center gap-1.5 font-mono text-[11px] font-bold text-indigo-700">
          {expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
          @{entry.tool_name}
        </div>
        <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold text-emerald-800">
          {entry.latency_ms} ms
        </span>
      </button>

      {expanded && (
        <div className="mt-2 space-y-1.5 border-t border-slate-200/80 pt-2">
          <div>
            <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
              Args
            </span>
            <pre className="mt-0.5 overflow-x-auto rounded-lg bg-slate-900 p-2 text-[10px] text-emerald-300">
              {JSON.stringify(args, null, 2)}
            </pre>
          </div>
          <div>
            <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
              DynamoDB / Tool Result
            </span>
            <p className="mt-0.5 rounded-lg bg-white p-2 text-[11px] font-medium text-slate-700 border border-slate-200">
              {entry.result_summary}
            </p>
          </div>
        </div>
      )}
    </div>
  );
}

export function AIReasoningDrawer({
  open,
  onClose,
  advisory,
  routes,
  offsetMinutes,
}: AIReasoningDrawerProps) {
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [qaAnswer, setQaAnswer] = useState<string | null>(null);
  const [qaTrace, setQaTrace] = useState<ToolTraceEntry[] | null>(null);

  if (!open || !advisory) return null;

  const activeTrace = qaTrace ?? advisory.tool_trace;

  const submitQuestion = async (q: string) => {
    const trimmed = q.trim();
    if (!trimmed) return;
    setAsking(true);
    try {
      const resp = await askAdvisor(trimmed, routes, offsetMinutes);
      setQaAnswer(resp.answer);
      setQaTrace(resp.tool_trace);
      setQuestion("");
    } catch (err) {
      setQaAnswer(err instanceof Error ? err.message : "Failed to reach Strands advisor");
    } finally {
      setAsking(false);
    }
  };

  return (
    <aside className="pointer-events-auto fixed right-4 top-16 bottom-4 z-30 flex w-[410px] max-w-[calc(100vw-2rem)] flex-col rounded-2xl border border-slate-200 bg-white/95 shadow-2xl backdrop-blur-md">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-indigo-600 text-white">
            <Bot className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-bold text-slate-900">AWS Strands AI Reasoning</h2>
            <div className="flex items-center gap-1.5 text-[11px] text-slate-500">
              <Cpu className="h-3 w-3 text-indigo-600" />
              <span>{advisory.engine}</span>
              <span>·</span>
              <span>{activeTrace.length} @tool calls</span>
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          aria-label="Close AI reasoning drawer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Scrollable Reasoning + Tool Trace */}
      <div className="thin-scrollbar flex-1 overflow-y-auto p-4 space-y-4">
        <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 p-3">
          <div className="flex items-center gap-1.5 text-[11px] font-bold text-indigo-800">
            <Sparkles className="h-3.5 w-3.5" />
            Proactive Route Verdict
          </div>
          <p className="mt-1 text-xs leading-relaxed text-slate-800">
            {advisory.detailed_reasoning}
          </p>
        </div>

        {qaAnswer && (
          <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3">
            <div className="text-[11px] font-bold text-emerald-800">Follow-Up Answer</div>
            <p className="mt-1 text-xs leading-relaxed text-slate-800">{qaAnswer}</p>
          </div>
        )}

        <div>
          <div className="mb-2 flex items-center gap-1.5 text-xs font-bold text-slate-800">
            <Terminal className="h-3.5 w-3.5 text-indigo-600" />
            Live DynamoDB @tool Execution Trace
          </div>
          <div className="space-y-2">
              {activeTrace.map((entry, idx) => (
              <ToolTraceItem key={`${entry.tool_name}-${idx}`} entry={entry} routes={routes} />
            ))}
          </div>
        </div>
      </div>

      {/* Optional Judge Mode Follow-up Input */}
      <div className="border-t border-slate-100 p-3 space-y-2 bg-slate-50/70 rounded-b-2xl">
        <div className="flex flex-wrap gap-1.5">
          {QUICK_CHIPS.map((chip) => (
            <button
              key={chip}
              type="button"
              disabled={asking}
              onClick={() => submitQuestion(chip)}
              className="rounded-full border border-indigo-200 bg-white px-2.5 py-1 text-[11px] font-medium text-indigo-700 hover:bg-indigo-50 transition"
            >
              {chip}
            </button>
          ))}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            submitQuestion(question);
          }}
          className="flex items-center gap-2"
        >
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask Strands Agent about fog or TTL..."
            className="flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-800 outline-none focus:border-indigo-500"
          />
          <button
            type="submit"
            disabled={asking || !question.trim()}
            className="flex h-8 w-8 items-center justify-center rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50"
            aria-label="Send follow-up question"
          >
            <Send className="h-3.5 w-3.5" />
          </button>
        </form>
      </div>
    </aside>
  );
}
