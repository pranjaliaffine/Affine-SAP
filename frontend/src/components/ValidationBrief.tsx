import type { TableLevelValidation, ValidationResult } from "../types";
import { buildBriefSummary } from "../lib/buildBriefSummary";
import { StatusChip } from "./StatusChip";

interface ValidationBriefProps {
  result: ValidationResult;
  tableLevelValidation: TableLevelValidation | null;
}

/**
 * Short executive summary of the run so far — shown before the layer picker.
 * Layer 2 is optional (only fetched once selected), so the brief degrades
 * gracefully to "not yet checked" until then.
 */
export function ValidationBrief({ result, tableLevelValidation }: ValidationBriefProps) {
  const brief = buildBriefSummary(result, tableLevelValidation);

  return (
    <section className="brief-card" aria-label="Validation summary">
      <div className="brief-header">
        <h3>Validation summary</h3>
        <div className="brief-header-meta">
          <StatusChip status={brief.status} />
        </div>
      </div>
      <p className="brief-headline">{brief.headline}</p>
      <ul className="brief-list">
        {brief.bullets.map((b) => (
          <li key={b}>{b}</li>
        ))}
      </ul>
    </section>
  );
}
