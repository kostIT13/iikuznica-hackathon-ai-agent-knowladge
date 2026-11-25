import type { RuleStep } from "../../../entities/chat";
import { formatPeriod } from "../../sources/model/format";
import { formatRubles } from "../model/format";

const outcomes: Record<RuleStep["outcome"], string> = {
  applied: "Применено",
  overridden: "Заменено исключением",
  below_threshold: "Порог не достигнут",
};

export function SignatoryTrace({ steps, selectedId, showSource }: {
  steps: RuleStep[];
  selectedId?: string;
  showSource: (chunkId: string) => void;
}) {
  return (
    <details className="signatory-trace">
      <summary>Почему выбран этот подписант?</summary>
      <ol>
        {steps.map((step, index) => (
          <li key={index}>
            <strong>{step.role}</strong>
            <span className="trace-outcome">{outcomes[step.outcome]}</span>
            <p>{formatPeriod(step.effective_from, step.effective_to)}</p>
            {step.min_amount_inclusive !== null && (
              <p>Порог от {formatRubles(step.min_amount_inclusive)} включительно</p>
            )}
            {step.overrides_role && (
              <p>Исключение к правилу для роли «{step.overrides_role}»</p>
            )}
            <button
              type="button"
              className="citation"
              aria-label={`Открыть основание для роли «${step.role}»`}
              aria-pressed={selectedId === step.chunk_id}
              onClick={() => showSource(step.chunk_id)}
            >Открыть основание</button>
          </li>
        ))}
      </ol>
    </details>
  );
}
