import type { Result } from "./chat";

export type Vote = "up" | "down";
export type JournalReason = "insufficient_evidence" | "conflicting_sources" | "search_only" | "technical_error";
export type FeedbackReport = {
  status_counts: Partial<Record<Result["status"] | "technical_error", number>>;
  votes: Record<Vote, number>;
  entries: { message_id: string; question: string | null; created_at: string; status: JournalReason }[];
  has_more: boolean;
};
