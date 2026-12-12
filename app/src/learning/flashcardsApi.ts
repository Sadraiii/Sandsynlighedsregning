// Flashcards client: seeded Pitman cards plus the user's own, with spaced repetition.
import { API_BASE } from "../api";

export const DECKS = ["definition", "formula", "distribution", "recognition"] as const;
export type Deck = (typeof DECKS)[number];

export const DECK_LABEL: Record<Deck, string> = {
  definition: "Definitions",
  formula: "Formulas",
  distribution: "Distributions",
  recognition: "Recognition patterns",
};

export const GRADES = [
  { grade: 0, label: "Again", key: "1" },
  { grade: 1, label: "Hard", key: "2" },
  { grade: 2, label: "Good", key: "3" },
  { grade: 3, label: "Easy", key: "4" },
] as const;

export interface ReviewState {
  ease: number;
  interval_days: number;
  reps: number;
  lapses: number;
  due_at: string;
  last_reviewed_at: string | null;
  last_grade: number | null;
}

export interface Flashcard {
  id: number;
  slug: string;
  deck: Deck;
  topic_code: string | null;
  front: string;
  back: string;
  reference: string | null;
  source: "seed" | "user";
  review: ReviewState | null;
  is_new: boolean;
  is_due: boolean;
}

export interface DeckStats {
  deck: string;
  total: number;
  due: number;
  new: number;
  learned: number;
}

export interface FlashcardStats {
  decks: DeckStats[];
  total: Omit<DeckStats, "deck">;
}

export interface DueResponse {
  cards: Flashcard[];
  due_count: number;
  new_count: number;
}

export interface NewCard {
  deck: Deck;
  front: string;
  back: string;
  topic_code?: string | null;
  reference?: string | null;
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(API_BASE + path, {
    ...init,
    headers: init?.body ? { "Content-Type": "application/json" } : undefined,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // keep status text
    }
    throw new Error(`${res.status}: ${detail}`);
  }
  return (await res.json()) as T;
}

/** Query string for deck/topic/text filters; empty values are left out. */
export function filterQuery(f: { deck?: string; topic?: string; q?: string; limit?: number }): string {
  const p = new URLSearchParams();
  if (f.deck) p.set("deck", f.deck);
  if (f.topic) p.set("topic", f.topic);
  if (f.q) p.set("q", f.q);
  if (f.limit) p.set("limit", String(f.limit));
  const s = p.toString();
  return s ? `?${s}` : "";
}

/** Human-readable "next review" text for a card. */
export function nextReviewLabel(card: Flashcard, now: Date = new Date()): string {
  if (!card.review) return "new";
  const ms = new Date(card.review.due_at).getTime() - now.getTime();
  if (ms <= 0) return "due now";
  const min = Math.round(ms / 60000);
  if (min < 60) return `in ${min} min`;
  const h = Math.round(min / 60);
  if (h < 48) return `in ${h} h`;
  return `in ${Math.round(h / 24)} days`;
}

export const flashcardsApi = {
  stats: () => call<FlashcardStats>("/flashcards/stats"),
  list: (f: { deck?: string; topic?: string; q?: string }) => call<Flashcard[]>(`/flashcards${filterQuery(f)}`),
  due: (f: { deck?: string; topic?: string; limit?: number }) => call<DueResponse>(`/flashcards/due${filterQuery(f)}`),
  review: (id: number, grade: number) =>
    call<Flashcard>(`/flashcards/${id}/review`, { method: "POST", body: JSON.stringify({ grade }) }),
  add: (card: NewCard) => call<Flashcard>("/flashcards", { method: "POST", body: JSON.stringify(card) }),
  remove: (id: number) => call<{ deleted: number }>(`/flashcards/${id}`, { method: "DELETE" }),
};
