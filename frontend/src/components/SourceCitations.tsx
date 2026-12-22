import { ChevronDown, Gauge, MapPin, Quote } from "lucide-react";
import type { Citation } from "../api/types";
import { formatScore } from "../lib/format";

interface SourceCitationsProps {
  citations: Citation[];
  expanded: boolean;
  onToggle: () => void;
  idPrefix: string;
  highlightNo: number | null;
}

export function SourceCitations({
  citations,
  expanded,
  onToggle,
  idPrefix,
  highlightNo,
}: SourceCitationsProps) {
  if (citations.length === 0) {
    return null;
  }
  const listId = `${idPrefix}-sources`;
  return (
    <div className={`sources ${expanded ? "is-expanded" : ""}`}>
      <button
        type="button"
        className="sources-toggle"
        onClick={onToggle}
        aria-expanded={expanded}
        aria-controls={listId}
      >
        <span className="sources-toggle-icon">
          <Quote size={14} />
        </span>
        <span className="sources-toggle-label">引用来源</span>
        <span className="sources-toggle-count">{citations.length}</span>
        <span className="sources-toggle-hint">
          {expanded ? "收起原文片段" : "查看原文片段与相似度"}
        </span>
        <ChevronDown size={16} className="sources-chevron" />
      </button>
      {expanded ? (
        <div className="source-list" id={listId}>
          {citations.map((citation) => (
            <div
              key={`${citation.citation_no}-${citation.chunk_id}`}
              id={`${idPrefix}-source-${citation.citation_no}`}
              className={`source-card ${
                highlightNo === citation.citation_no ? "is-highlighted" : ""
              }`}
            >
              <div className="source-head">
                <span className="source-number">{citation.citation_no}</span>
                <div className="source-heading">
                  <div className="source-title">{citation.document_title}</div>
                  <div className="source-locator">
                    <MapPin size={12} />
                    <span>{citation.locator}</span>
                  </div>
                </div>
                <span
                  className="source-score"
                  title="查询向量与片段向量的余弦相似度"
                >
                  <Gauge size={12} />
                  {formatScore(citation.score)}
                </span>
              </div>
              <p className="source-quote">{citation.quote}</p>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
