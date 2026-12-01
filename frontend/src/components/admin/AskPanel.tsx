import { useState } from "react";
import type { FormEvent } from "react";
import { Sparkles, LoaderCircle, CornerDownLeft } from "lucide-react";
import { useWrite } from "../../services/queries";
import { Panel, Notice, button, input, primary } from "./ConsoleUI";

interface AnswerRow {
  label: string;
  value: number;
}
interface AskResponse {
  answerable: boolean;
  question?: string;
  message?: string;
  query?: {
    metric: string;
    aggregate: string;
    group_by: string | null;
    filters: Record<string, unknown>;
  };
  total?: number;
  rows?: AnswerRow[];
  scope?: string | null;
}

const EXAMPLES = [
  "How many valid check-ins so far?",
  "Which house is leading on points?",
  "How many students are in Grade 11?",
];

export default function AskPanel() {
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<AskResponse | null>(null);
  const ask = useWrite();

  async function submit(e: FormEvent) {
    e.preventDefault();
    const message = question.trim();
    if (!message || ask.isPending) return;
    try {
      const data = await ask.mutateAsync({ path: "/ai/ask/", body: { message } });
      setResult(data as AskResponse);
    } catch {
      // The error is rendered from ask.error below.
    }
  }

  function useExample(example: string) {
    setQuestion(example);
    setResult(null);
  }

  return (
    <Panel>
      <div className="mb-4 flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-amber-300/20 bg-amber-300/10 text-amber-300">
          <Sparkles className="h-5 w-5" />
        </span>
        <div className="min-w-0">
          <h2 className="font-semibold text-white">Ask your data</h2>
          <p className="mt-1 text-xs leading-5 text-neutral-500">
            Questions run against live season records. Every answer shows the
            exact query that produced it.
          </p>
        </div>
      </div>

      <form onSubmit={submit} className="space-y-3">
        <label className="block">
          <span className="sr-only">Ask a question about the campus records</span>
          <input
            className={input}
            value={question}
            maxLength={400}
            placeholder="e.g. How many events are ongoing?"
            onChange={(e) => {
              setQuestion(e.target.value);
              setResult(null);
            }}
          />
        </label>
        <div className="flex flex-wrap items-center gap-2">
          <button type="submit" className={primary} disabled={ask.isPending || !question.trim()}>
            {ask.isPending ? (
              <LoaderCircle className="h-4 w-4 animate-spin" />
            ) : (
              <CornerDownLeft className="h-4 w-4" />
            )}
            {ask.isPending ? "Asking…" : "Ask"}
          </button>
          {EXAMPLES.map((example) => (
            <button
              key={example}
              type="button"
              className={`${button} !min-h-9 !px-3 !text-xs`}
              onClick={() => useExample(example)}
            >
              {example}
            </button>
          ))}
        </div>
      </form>

      {ask.isError && (
        <div className="mt-4">
          <Notice error={ask.error} />
        </div>
      )}

      {result && (
        <div className="mt-5 space-y-4" aria-live="polite">
          {result.answerable ? (
            <>
              <div className="rounded-xl border border-amber-300/15 bg-amber-400/5 p-4">
                <p className="text-3xl font-semibold text-white">
                  {Number(result.total ?? 0).toLocaleString()}
                </p>
                <p className="mt-1 break-words text-sm text-neutral-400">
                  {result.query?.group_by
                    ? `Grouped by ${result.query.group_by.replaceAll("_", " ")}`
                    : "Total"}
                  {result.scope ? ` · ${result.scope}` : ""}
                </p>
              </div>
              {!!result.rows?.length && (
                <div className="divide-y divide-white/5 rounded-xl border border-white/10">
                  {result.rows.map((row) => (
                    <div key={row.label} className="flex items-center justify-between gap-3 px-4 py-2.5">
                      <span className="min-w-0 truncate text-sm text-neutral-300">{row.label}</span>
                      <span className="shrink-0 text-sm font-medium text-amber-300">
                        {row.value.toLocaleString()}
                      </span>
                    </div>
                  ))}
                </div>
              )}
              {result.query && (
                <div>
                  <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-widest text-neutral-500">
                    Query that produced this answer
                  </p>
                  <pre className="overflow-x-auto rounded-xl border border-white/10 bg-neutral-950 p-3 text-[11px] leading-5 text-emerald-200/90">
                    {JSON.stringify(result.query, null, 2)}
                  </pre>
                </div>
              )}
            </>
          ) : (
            <p className="rounded-xl border border-white/10 bg-white/[.025] p-4 text-sm leading-6 text-neutral-400">
              {result.message}
            </p>
          )}
        </div>
      )}
    </Panel>
  );
}
