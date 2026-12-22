import {
  Check,
  ChevronDown,
  CircleAlert,
  ListTree,
  Search,
  Sparkles,
} from "lucide-react";
import type { StreamStage, ToolStartedData, TraceStep } from "../api/types";
import { formatDuration } from "../lib/format";

interface AgentTraceProps {
  trace: TraceStep[];
  live?: boolean;
  activeTool?: ToolStartedData | null;
  stage?: StreamStage;
  step?: number;
  maxSteps?: number;
}

const STAGE_COPY: Record<StreamStage, string> = {
  connecting: "正在连接推理服务…",
  thinking: "正在理解问题，规划下一步…",
  searching: "正在当前知识库中检索相关片段…",
  writing: "正在阅读检索结果，组织带引用的回答…",
  stopping: "正在停止生成并保存已有内容…",
};

function TraceRow({
  trace,
  active = false,
}: {
  trace: Partial<TraceStep> & { query?: string };
  active?: boolean;
}) {
  const query = trace.query || "语义检索";
  return (
    <li className={`trace-row ${active ? "is-active" : ""} ${trace.error ? "has-error" : ""}`}>
      <span className="trace-bullet">
        {active ? (
          <span className="mini-spinner" />
        ) : trace.error ? (
          <CircleAlert size={14} />
        ) : (
          <Check size={14} />
        )}
      </span>
      <span className="trace-icon">
        <Search size={14} />
      </span>
      <span className="trace-copy">
        <span className="trace-query">
          {active ? "正在检索" : "检索"}
          <span className="trace-quote">「{query}」</span>
        </span>
        <span className="trace-meta">
          {active ? (
            "pgvector 余弦相似度检索中…"
          ) : trace.error ? (
            trace.error
          ) : (
            <>
              {trace.result_count ?? 0} 个片段
              <span className="dot-sep">·</span>
              {formatDuration(trace.duration_ms ?? 0)}
            </>
          )}
        </span>
      </span>
    </li>
  );
}

export function AgentTrace({
  trace,
  live = false,
  activeTool = null,
  stage = "thinking",
  step = 0,
  maxSteps = 0,
}: AgentTraceProps) {
  if (!live && trace.length === 0) {
    return null;
  }
  const rows = (
    <ol className="trace-list">
      {trace.map((item, index) => (
        <TraceRow key={`${item.step}-${item.query}-${index}`} trace={item} />
      ))}
      {activeTool ? (
        <TraceRow
          key={`active-${activeTool.id}`}
          active
          trace={{ query: activeTool.query }}
        />
      ) : null}
    </ol>
  );

  if (!live) {
    return (
      <details className="trace-details">
        <summary>
          <span className="trace-summary-left">
            <ListTree size={15} />
            检索过程
            <span className="trace-pill">{trace.length} 次向量检索</span>
          </span>
          <ChevronDown size={15} className="trace-chevron" />
        </summary>
        <div className="trace-details-body">{rows}</div>
      </details>
    );
  }

  return (
    <div className="agent-activity" aria-live="polite">
      <div className="agent-activity-head">
        <span className="agent-activity-title">
          <Sparkles size={14} />
          Agent 执行过程
        </span>
        {maxSteps > 0 ? (
          <span className="agent-step-badge">
            步骤 {Math.max(1, Math.min(step || 1, maxSteps))} / {maxSteps}
          </span>
        ) : null}
      </div>
      {trace.length > 0 || activeTool ? rows : null}
      {stage !== "writing" ? (
        <div className={`agent-current agent-current-${stage}`}>
          {stage === "stopping" ? (
            <span className="mini-spinner" />
          ) : (
            <span className="pulse-dot" />
          )}
          <span>{STAGE_COPY[stage]}</span>
        </div>
      ) : (
        <div className="agent-current agent-current-writing">
          <span className="pulse-dot" />
          <span>正在输出回答，并标注引用编号…</span>
        </div>
      )}
    </div>
  );
}
