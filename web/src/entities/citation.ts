export type Citation = {
  chunk_id: string;
  version_id: string;
  document_title: string;
  document_number?: string;
  version_status: "current" | "archived" | "future";
  effective_from: string;
  effective_to: string | null;
  locator:
    | { kind: "section"; section: string; part?: number | null; subsection?: string | null; table_rows?: string | null }
    | { kind: "page"; page: number; section?: string | null; part?: number | null };
  excerpt: string;
  parent_excerpt?: string | null;
  source_url: string;
};
