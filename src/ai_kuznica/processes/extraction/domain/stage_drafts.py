"""Strict process-stage drafts that remain separate from active process rules."""

from pydantic import BaseModel, ConfigDict, Field

from ai_kuznica.processes.extraction.domain.stages import ProcessStageParagraph


class StageEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version_id: str = Field(min_length=1, max_length=100)
    section: str = Field(min_length=1, max_length=200)
    part: int = Field(ge=1)
    page: int | None = Field(default=None, ge=1)
    source_quote: str = Field(min_length=1, max_length=6000)


class StageFact(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    value: str = Field(min_length=1, max_length=2000)
    confidence: float = Field(ge=0, le=1)
    evidence: StageEvidence


class ProcessStageDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    process_scope: StageFact | None = None
    stage_name: StageFact
    responsible: list[StageFact]
    participants: list[StageFact]
    preconditions: list[StageFact]
    inputs: list[StageFact]
    decision_or_transition: list[StageFact]
    outputs: list[StageFact]
    deadlines: list[StageFact]
    return_conditions: list[StageFact]
    exceptions: list[StageFact]
    ambiguities: list[str]


class UnmappedProcessParagraph(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    evidence: StageEvidence
    reason: str = Field(min_length=1, max_length=1000)


class ProcessStageDrafts(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    stages: list[ProcessStageDraft]
    unmapped_paragraphs: list[UnmappedProcessParagraph]


def validate_stage_evidence(
    drafts: ProcessStageDrafts,
    sources: tuple[ProcessStageParagraph, ...],
) -> ProcessStageDrafts:
    known = {
        (source.version_id, source.section, source.part, source.page): source.text
        for source in sources
    }

    def verify(evidence: StageEvidence) -> None:
        source_text = known.get(
            (evidence.version_id, evidence.section, evidence.part, evidence.page)
        )
        if source_text is None or evidence.source_quote not in source_text:
            raise ValueError("process-stage evidence does not match source paragraph")

    for stage in drafts.stages:
        facts = [stage.stage_name, *stage.responsible, *stage.participants]
        if stage.process_scope is not None:
            facts.append(stage.process_scope)
        facts.extend(stage.preconditions)
        facts.extend(stage.inputs)
        facts.extend(stage.decision_or_transition)
        facts.extend(stage.outputs)
        facts.extend(stage.deadlines)
        facts.extend(stage.return_conditions)
        facts.extend(stage.exceptions)
        for fact in facts:
            verify(fact.evidence)
    for paragraph in drafts.unmapped_paragraphs:
        verify(paragraph.evidence)
    return drafts
