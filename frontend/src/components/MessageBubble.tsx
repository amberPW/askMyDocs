import { useState } from "react";
import {
  AlertCircle,
  Check,
  Copy,
  OctagonPause,
  Sparkles,
} from "lucide-react";
import type {
  Citation,
  Message,
  MessageStatus,
  StreamStage,
  ToolStartedData,
  TraceStep,
} from "../api/types";
import { formatClock } from "../lib/format";
import { AgentTrace } from "./AgentTrace";
import { MarkdownLite } from "./MarkdownLite";
import { SourceCitations } from "./SourceCitations";

export function UserMessage({ message }: { message: Message }) {
  return (
    <article className="message message-user" aria-label="你的提问">
      <div className="message-main user-main">
        <div className="user-bubble">{message.content}</div>
        <div className="user-meta">
          <time dateTime={message.created_at}>{formatClock(message.created_at)}</time>
        </div>
      </div>
      <div className="avatar avatar-user" aria-hidden="true">
        你
      </div>
    </article>
  );
}

export interface AssistantCardProps {
  id: string;
  content: string;
  status: MessageStatus;
  citations: Citation[];
  trace: TraceStep[];
  createdAt: string;
  live?: boolean;
  stage?: StreamStage;
  activeTool?: ToolStartedData | null;
  step?: number;
  maxSteps?: number;
}

function StatusChip({ live, status, stage }: { live: boolean; status: MessageStatus; stage?: StreamStage }) {
  if (live) {
    return (
      <span className={`answer-chip ${stage === "stopping" ? "chip-muted" : "chip-live"}`}>
        <span className={stage === "stopping" ? "mini-spinner" : "pulse-dot"} />
        {stage === "stopping" ? "正在停止" : "正在生成"}
      </span>
    );
  }
  if (status === "failed") {
    return (
      <span className="answer-chip chip-error">
        <AlertCircle size={12} />
        生成失败
      </span>
    );
  }
  if (status === "stopped") {
    return (
      <span className="answer-chip chip-muted">
        <OctagonPause size={12} />
        已停止
      </span>
    );
  }
  if (status === "streaming") {
    return (
      <span className="answer-chip chip-muted">
        <AlertCircle size={12} />
        生成中断
      </span>
    );
  }
  return null;
}

export function AssistantCard({
  id,
  content,
  status,
  citations,
  trace,
  createdAt,
  live = false,
  stage = "thinking",
  activeTool = null,
  step = 0,
  maxSteps = 0,
}: AssistantCardProps) {
  const [sourcesExpanded, setSourcesExpanded] = useState(false);
  const [highlightNo, setHighlightNo] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);
  const domPrefix = live ? "live-answer" : `msg-${id}`;
  const hasContent = content.length > 0;

  const handleCitationClick = (citationNo: number) => {
    setSourcesExpanded(true);
    setHighlightNo(citationNo);
    window.setTimeout(() => {
      document
        .getElementById(`${domPrefix}-source-${citationNo}`)
        ?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }, 80);
  };

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard may be unavailable on insecure origins; the answer stays selectable.
    }
  };

  let emptyState: React.ReactNode = null;
  if (!hasContent) {
    if (live) {
      emptyState = (
        <div className="answer-skeleton" aria-label="正在等待模型生成内容">
          <span />
          <span />
          <span />
        </div>
      );
    } else if (status === "failed") {
      emptyState = (
        <div className="answer-unavailable">
          <AlertCircle size={17} />
          <span>这次没有生成有效回答，请重新提问或稍后重试。</span>
        </div>
      );
    } else if (status === "stopped") {
      emptyState = (
        <div className="answer-unavailable">
          <OctagonPause size={17} />
          <span>生成已停止，没有产生回答内容。</span>
        </div>
      );
    } else if (status === "streaming") {
      emptyState = (
        <div className="answer-unavailable">
          <AlertCircle size={17} />
          <span>这次生成被中断了，请重新提问。</span>
        </div>
      );
    } else {
      emptyState = (
        <div className="answer-unavailable">
          <AlertCircle size={17} />
          <span>模型没有返回内容，请换一种问法再试。</span>
        </div>
      );
    }
  }

  return (
    <article
      className={`message message-assistant ${live ? "is-live" : ""}`}
      aria-label="AskMyDocs 的回答"
      aria-busy={live}
    >
      <div className="avatar avatar-assistant" aria-hidden="true">
        <Sparkles size={17} />
      </div>
      <div className="message-main assistant-main">
        <div className="assistant-head">
          <div className="assistant-identity">
            <span className="assistant-name">AskMyDocs</span>
            <span className="assistant-sub">知识库助手</span>
          </div>
          <div className="assistant-head-right">
            <StatusChip live={live} status={status} stage={stage} />
            <time dateTime={createdAt}>{formatClock(createdAt)}</time>
          </div>
        </div>

        <div className="assistant-card">
          <AgentTrace
            trace={trace}
            live={live}
            activeTool={activeTool}
            stage={stage}
            step={step}
            maxSteps={maxSteps}
          />
          {hasContent ? (
            <div className="answer-content">
              <MarkdownLite
                content={content}
                citations={citations}
                onCitationClick={handleCitationClick}
              />
              {live ? <span className="stream-cursor" aria-hidden="true" /> : null}
            </div>
          ) : (
            emptyState
          )}
          <SourceCitations
            citations={citations}
            expanded={sourcesExpanded}
            onToggle={() => setSourcesExpanded((value) => !value)}
            idPrefix={domPrefix}
            highlightNo={highlightNo}
          />
          {!live && hasContent ? (
            <div className="answer-actions">
              <button type="button" className="message-action" onClick={handleCopy}>
                {copied ? <Check size={14} /> : <Copy size={14} />}
                {copied ? "已复制" : "复制回答"}
              </button>
              <span className="answer-footnote">回答基于知识库检索片段生成</span>
            </div>
          ) : null}
        </div>
      </div>
    </article>
  );
}

export function PersistedMessage({ message }: { message: Message }) {
  if (message.role === "user") {
    return <UserMessage message={message} />;
  }
  return (
    <AssistantCard
      id={message.id}
      content={message.content}
      status={message.status}
      citations={message.citations}
      trace={message.trace}
      createdAt={message.created_at}
    />
  );
}
