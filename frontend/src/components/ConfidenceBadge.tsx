interface Props {
  confidence: number;
  found: boolean;
  edited?: boolean;
}

export function confidenceTier(confidence: number, found: boolean): "high" | "medium" | "low" {
  if (!found) return "low";
  if (confidence >= 0.85) return "high";
  if (confidence >= 0.6) return "medium";
  return "low";
}

export default function ConfidenceBadge({ confidence, found, edited }: Props) {
  if (edited) {
    return <span className="confidence-badge confidence-edited">Edited</span>;
  }
  const tier = confidenceTier(confidence, found);
  const label = found ? `${Math.round(confidence * 100)}%` : "not found";
  return <span className={`confidence-badge confidence-${tier}`}>{label}</span>;
}
