import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ErrorNote, Panel } from "../components/ui";
import {
  DECKS,
  DECK_LABEL,
  type Deck,
  type Flashcard,
  GRADES,
  flashcardsApi,
  nextReviewLabel,
} from "../learning/flashcardsApi";
import { useAsync } from "../useAsync";

type Mode = "study" | "browse" | "add";

function CardText({ text }: { text: string }) {
  return <p className="source-text whitespace-pre-wrap">{text}</p>;
}

function Meta({ card }: { card: Flashcard }) {
  return (
    <p className="text-xs text-slate-500">
      {DECK_LABEL[card.deck] ?? card.deck}
      {card.topic_code ? ` · section ${card.topic_code}` : ""}
      {card.reference ? ` · ${card.reference}` : ""}
      {card.source === "user" ? " · your card" : ""}
    </p>
  );
}

function Study({ deck, topic, onChange }: { deck: string; topic: string; onChange: () => void }) {
  const [queue, setQueue] = useState<Flashcard[]>([]);
  const [counts, setCounts] = useState({ due: 0, new: 0 });
  const [shown, setShown] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(0);

  const load = useCallback(() => {
    flashcardsApi.due({ deck, topic, limit: 20 }).then(
      (r) => {
        setQueue(r.cards);
        setCounts({ due: r.due_count, new: r.new_count });
        setShown(false);
      },
      (e: unknown) => setError(String(e instanceof Error ? e.message : e)),
    );
  }, [deck, topic]);

  useEffect(load, [load]);
  const card = queue[0];

  const grade = useCallback(
    async (g: number) => {
      if (!card) return;
      try {
        await flashcardsApi.review(card.id, g);
        setDone((d) => d + 1);
        const rest = queue.slice(1);
        setShown(false);
        onChange();
        if (rest.length === 0) load();
        else setQueue(rest);
      } catch (e) {
        setError(String(e instanceof Error ? e.message : e));
      }
    },
    [card, queue, load, onChange],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      if (e.key === " " && !shown) {
        e.preventDefault();
        setShown(true);
      } else if (shown) {
        const g = GRADES.find((x) => x.key === e.key);
        if (g) void grade(g.grade);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [shown, grade]);

  if (error) return <ErrorNote error={error} />;
  if (!card) {
    return (
      <Panel title="Study">
        <p className="text-sm text-slate-600">
          {done > 0 ? `Done: ${done} cards reviewed. ` : ""}Nothing due with these filters. Come back later or pick
          another deck.
        </p>
      </Panel>
    );
  }
  return (
    <Panel
      title="Study"
      right={
        <span className="text-xs text-slate-500">
          {counts.due} due · {counts.new} new · {done} reviewed
        </span>
      }
    >
      <div className="space-y-3">
        <Meta card={card} />
        <div className="rounded border border-slate-200 bg-white p-4 text-base">
          <CardText text={card.front} />
        </div>
        {shown ? (
          <>
            <div className="rounded border border-sky-200 bg-sky-50 p-4">
              <CardText text={card.back} />
            </div>
            <div className="flex flex-wrap gap-2">
              {GRADES.map((g) => (
                <button
                  key={g.grade}
                  type="button"
                  onClick={() => void grade(g.grade)}
                  className={`rounded px-3 py-1.5 text-sm font-medium ${
                    g.grade === 0 ? "bg-rose-100 text-rose-900 hover:bg-rose-200" : "bg-slate-100 hover:bg-slate-200"
                  }`}
                >
                  {g.label} <span className="text-xs text-slate-500">({g.key})</span>
                </button>
              ))}
            </div>
          </>
        ) : (
          <button
            type="button"
            onClick={() => setShown(true)}
            className="rounded bg-sky-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-sky-800"
          >
            Show answer <span className="text-xs opacity-75">(Space)</span>
          </button>
        )}
      </div>
    </Panel>
  );
}

function Browse({ deck, topic, version, onChange }: { deck: string; topic: string; version: number; onChange: () => void }) {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const { data, error, loading } = useAsync(() => flashcardsApi.list({ deck, topic, q: query }), [deck, topic, query, version]);

  useEffect(() => {
    const t = setTimeout(() => setQuery(q.trim()), 250);
    return () => clearTimeout(t);
  }, [q]);

  const remove = async (id: number) => {
    await flashcardsApi.remove(id);
    onChange();
  };

  return (
    <Panel title="All cards (quick reference)" right={<span className="text-xs text-slate-500">{data?.length ?? 0} cards</span>}>
      <input
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Search cards, e.g. memoryless, Bayes, ventetid, varians"
        className="mb-3 w-full rounded border border-slate-300 px-2 py-1 text-sm"
      />
      {error && <ErrorNote error={error} />}
      {loading && !data && <p className="text-sm text-slate-500">Loading…</p>}
      <ul className="divide-y divide-slate-100">
        {data?.map((c) => (
          <li key={c.id} className="py-2">
            <button type="button" className="w-full text-left" onClick={() => setOpen(open === c.id ? null : c.id)}>
              <span className="text-sm font-medium">{c.front}</span>
              <span className="ml-2 text-xs text-slate-400">{nextReviewLabel(c)}</span>
            </button>
            {open === c.id && (
              <div className="mt-2 space-y-1 rounded bg-slate-50 p-3">
                <CardText text={c.back} />
                <div className="flex items-center gap-3">
                  <Meta card={c} />
                  {c.source === "user" && (
                    <button type="button" onClick={() => void remove(c.id)} className="text-xs text-rose-700 underline">
                      Delete
                    </button>
                  )}
                </div>
              </div>
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function AddCard({ topic, onAdded }: { topic: string; onAdded: () => void }) {
  const [deck, setDeck] = useState<Deck>("formula");
  const [front, setFront] = useState("");
  const [back, setBack] = useState("");
  const [topicCode, setTopicCode] = useState(topic);
  const [reference, setReference] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await flashcardsApi.add({ deck, front, back, topic_code: topicCode || null, reference: reference || null });
      setFront("");
      setBack("");
      setMsg("Card added.");
      onAdded();
    } catch (err) {
      setMsg(String(err instanceof Error ? err.message : err));
    }
  };

  const input = "w-full rounded border border-slate-300 px-2 py-1 text-sm";
  return (
    <Panel title="Add your own card">
      <form onSubmit={(e) => void submit(e)} className="space-y-2">
        <div className="flex flex-wrap gap-2">
          <select value={deck} onChange={(e) => setDeck(e.target.value as Deck)} className="rounded border border-slate-300 px-2 py-1 text-sm">
            {DECKS.map((d) => (
              <option key={d} value={d}>
                {DECK_LABEL[d]}
              </option>
            ))}
          </select>
          <input value={topicCode} onChange={(e) => setTopicCode(e.target.value)} placeholder="Section, e.g. 4.2" className="w-36 rounded border border-slate-300 px-2 py-1 text-sm" />
          <input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="Reference, e.g. Pitman p. 279" className="flex-1 rounded border border-slate-300 px-2 py-1 text-sm" />
        </div>
        <textarea value={front} onChange={(e) => setFront(e.target.value)} placeholder="Front" rows={2} className={input} required />
        <textarea value={back} onChange={(e) => setBack(e.target.value)} placeholder="Back" rows={4} className={input} required />
        <div className="flex items-center gap-3">
          <button type="submit" className="rounded bg-sky-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-sky-800">
            Add card
          </button>
          {msg && <span className="text-sm text-slate-600">{msg}</span>}
        </div>
      </form>
    </Panel>
  );
}

export default function FlashcardsPage() {
  const [params, setParams] = useSearchParams();
  const deck = params.get("deck") ?? "";
  const topic = params.get("topic") ?? "";
  const [mode, setMode] = useState<Mode>("study");
  const [version, setVersion] = useState(0);
  const bump = useCallback(() => setVersion((v) => v + 1), []);
  const { data: stats, error } = useAsync(() => flashcardsApi.stats(), [version]);

  const setFilter = (key: "deck" | "topic", value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next);
  };

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Flashcards</h1>
      {error && <ErrorNote error={error} />}
      {stats && (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {stats.decks.map((d) => (
            <button
              key={d.deck}
              type="button"
              onClick={() => setFilter("deck", deck === d.deck ? "" : d.deck)}
              className={`rounded border p-2 text-left text-sm ${deck === d.deck ? "border-sky-500 bg-sky-50" : "border-slate-200 bg-white hover:bg-slate-50"}`}
            >
              <div className="font-medium">{DECK_LABEL[d.deck as Deck] ?? d.deck}</div>
              <div className="text-xs text-slate-500">
                {d.total} cards · {d.due} due · {d.new} new · {d.learned} learned
              </div>
            </button>
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-1">
          Topic
          <input
            value={topic}
            onChange={(e) => setFilter("topic", e.target.value.trim())}
            placeholder="e.g. 4 or 4.2"
            className="w-28 rounded border border-slate-300 px-2 py-1"
          />
        </label>
        {(deck || topic) && (
          <button type="button" className="text-sky-700 underline" onClick={() => setParams(new URLSearchParams())}>
            Clear filters
          </button>
        )}
        <span className="ml-auto flex gap-1">
          {(["study", "browse", "add"] as const).map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => setMode(m)}
              className={`rounded px-3 py-1 ${mode === m ? "bg-slate-800 text-white" : "bg-slate-100 hover:bg-slate-200"}`}
            >
              {m === "study" ? "Study" : m === "browse" ? "Browse" : "Add card"}
            </button>
          ))}
        </span>
      </div>
      {mode === "study" && <Study key={`${deck}|${topic}`} deck={deck} topic={topic} onChange={bump} />}
      {mode === "browse" && <Browse deck={deck} topic={topic} version={version} onChange={bump} />}
      {mode === "add" && <AddCard topic={topic} onAdded={bump} />}
    </div>
  );
}
