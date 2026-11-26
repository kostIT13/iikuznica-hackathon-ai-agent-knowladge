import type { Citation } from "./citation";

export type Stage = "routing" | "retrieving" | "checking_versions" | "generating";
export type RuleStep = {
  outcome: "applied" | "overridden" | "below_threshold";
  role: string;
  chunk_id: string;
  effective_from: string;
  effective_to: string | null;
  min_amount_inclusive: string | null;
  overrides_role: string | null;
};
type Ids = { run_id: string; conversation_id: string };

export type Result = Ids & {
  as_of: string;
  escalated_for_review?: boolean;
  generation_mode: "api" | "template" | "none";
  applied_conditions: {
    contract_type?: string;
    legal_entity?: string;
    amount?: string;
    currency?: "RUB";
    stage?: string;
  };
  citations: Citation[];
  sub_results?: Array<{
    question: string;
    status: "answered" | "needs_clarification" | "insufficient_evidence" | "conflicting_sources" | "search_only";
    summary?: string | null;
    role?: string | null;
    citations: Citation[];
  }>;
} & (
  | { status: "answered"; answer: { summary: string; role?: string; decision_trace?: RuleStep[] } }
  | { status: "needs_clarification"; clarification: { id: string; field: "amount" | "process_scope" | "stage"; question: string; suggested_values?: string[] } }
  | { status: "insufficient_evidence" | "conflicting_sources" | "search_only" }
);

export type ChatRequest = {
  client_message_id: string;
} & (
  | { text: string; as_of?: string; conversation_id?: string }
  | { conversation_id: string; clarification_id: string; value: string }
);
