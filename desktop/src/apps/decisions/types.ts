export type DecisionType =
  | "single_select"
  | "multi_select"
  | "approve_deny"
  | "free_text";

export type DecisionStatus = "pending" | "answered" | "expired" | "superseded" | "withdrawn";

export interface DecisionOption {
  label: string;
  value: string;
  recommended?: boolean;
  rationale?: string;
}

export interface DecisionAnswer {
  value: string | string[];
  answered_by?: string;
  reported_by?: string;
  answered_at?: number;
  source?: string;
  other_value?: string | null;
  note?: string | null;
}

export interface DecisionNote {
  id: string;
  text: string;
  author: string;
  source: string;
  created_at: number | string;
}

export interface Decision {
  id: string;
  from_agent: string;
  /** The asker's name; absent from an older controller. */
  from_name?: string | null;
  project_id: string | null;
  question: string;
  type: DecisionType;
  options: DecisionOption[];
  context?: string | null;
  priority: "normal" | "blocking";
  status: DecisionStatus;
  answer?: DecisionAnswer | null;
  created_at: number | string;
  deadline?: number | null;
  parent_decision_id?: string | null;
  notes?: DecisionNote[];
  withdraw_reason?: string | null;
  withdrawn_at?: number | null;
  withdrawn_by?: string | null;
  /** The name of who withdrew it; absent from an older controller. */
  withdrawn_by_name?: string | null;
  metadata?: Record<string, unknown> | null;
}

export type TabKey = "pending" | "answered" | "withdrawn";

export const TAB_LABEL: Record<TabKey, string> = {
  pending: "Pending",
  answered: "Archive",
  withdrawn: "Withdrawn",
};
