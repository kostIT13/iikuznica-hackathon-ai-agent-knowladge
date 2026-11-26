import { requireSuccess } from "../../../shared/api/http";

export type ReviewStatus = "compliant" | "deviation" | "not_verifiable";

export type ContractFinding = {
  finding_id: string;
  requirement: string;
  status: ReviewStatus;
  basis: "consistent" | "contradicts" | "ambiguous" | "missing_evidence";
  explanation: string;
  contract_evidence: { source_id: string; locator: string; quote: string }[];
  policy_evidence: { version_id: string; chunk_id: string; locator: string; quote: string }[];
  limitation: string | null;
};

export type ContractReviewReport = {
  review_id: string;
  as_of: string;
  contract_name: string;
  findings: ContractFinding[];
};

function contentType(file: File): string {
  const extension = file.name.toLowerCase().split(".").at(-1);
  if (extension === "pdf") return "application/pdf";
  if (extension === "docx") {
    return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  }
  throw new Error("Выберите файл DOCX или PDF.");
}

export async function analyzeContract(
  file: File,
  asOf: string,
  signal: AbortSignal,
): Promise<ContractReviewReport> {
  const query = new URLSearchParams({ as_of: asOf });
  const response = await requireSuccess(await fetch(
    "/api/v1/contract-review/analyze?" + query,
    {
      method: "POST",
      headers: { "Content-Type": contentType(file) },
      body: file,
      signal,
      cache: "no-store",
    },
  ));
  return response.json();
}
