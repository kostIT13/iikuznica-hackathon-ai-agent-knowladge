import type { Citation } from "../../src/entities/citation";
import type { ContractReviewReport } from "../../src/features/contract-review/api/review";

export const syntheticContractReview: ContractReviewReport = {
  review_id: "d8b60656-3db9-42de-b884-eed51d8aa4b6",
  as_of: "2026-11-27",
  contract_name: "Загруженный проект · cccccccccccc",
  findings: [
    {
      finding_id: "2ca7ab25-25e6-4cef-9f8e-762af24c39ba",
      requirement: "Агент передает отчет в течение 10 календарных дней.",
      status: "deviation",
      basis: "contradicts",
      explanation: "Формулировки совпадают, но числовые условия различаются.",
      contract_evidence: [{
        source_id: "contract:fixture:1",
        locator: "п. 4.2",
        quote: "Агент передает отчет в течение 10 календарных дней.",
      }],
      policy_evidence: [{
        version_id: "policy-test-v1",
        chunk_id: "b1a43052-ad94-47f4-b9cd-05e2c9f4bd11",
        locator: "п. 3.1",
        quote: "3.1. Агент передает отчет в течение 5 календарных дней.",
      }],
      limitation: null,
    },
    {
      finding_id: "fc1907ec-ea9b-41e4-a774-65f869c37767",
      requirement: "Определить ответственность за сохранность документов.",
      status: "not_verifiable",
      basis: "ambiguous",
      explanation: "Найдено возможное правило, но его смысловое соответствие не установлено.",
      contract_evidence: [{
        source_id: "contract:fixture:2",
        locator: "п. 8.1",
        quote: "Ответственность сторон определяется применимым законодательством.",
      }],
      policy_evidence: [{
        version_id: "policy-test-v1",
        chunk_id: "5fd1ad1e-a690-4613-b86f-71f7fb52da74",
        locator: "п. 6.4",
        quote: "Агент обеспечивает сохранность полученных документов.",
      }],
      limitation: "Нужна экспертная проверка пары цитат; отсутствие точного совпадения не доказывает нарушение.",
    },
    {
      finding_id: "c48ecedf-f7ac-4f73-8abd-940ff849cf0a",
      requirement: "Уведомить о смене банковских реквизитов.",
      status: "not_verifiable",
      basis: "missing_evidence",
      explanation: "Для этого фрагмента не найдено доступное правило.",
      contract_evidence: [{
        source_id: "contract:fixture:3",
        locator: "п. 9.2",
        quote: "О смене реквизитов сторона сообщает контрагенту письменно.",
      }],
      policy_evidence: [],
      limitation: "Без доступного и действующего основания нельзя подтвердить соответствие или нарушение.",
    },
  ],
};

export const syntheticPolicyCitation: Citation = {
  chunk_id: "b1a43052-ad94-47f4-b9cd-05e2c9f4bd11",
  version_id: "policy-test-v1",
  document_title: "Синтетический регламент Р-TEST",
  document_number: "Р-TEST",
  version_status: "current",
  effective_from: "2026-01-01",
  effective_to: "2026-12-01",
  locator: { kind: "section", section: "3.1" },
  excerpt: "3.1. Агент передает отчет в течение 5 календарных дней.",
  source_url: "/api/v1/documents/policy-test/versions/policy-test-v1/file",
};
