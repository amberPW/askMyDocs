import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  AlertCircle,
  ArrowDown,
  BookOpen,
  ChevronRight,
  FileText,
  ListChecks,
  Menu,
  Plus,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import type {
  Conversation,
  KnowledgeBase,
  Message,
  SystemStatus,
} from "../api/types";
import type {
  ActiveStream,
  ChatErrorState,
} from "../hooks/useChatStream";
import { formatCount } from "../lib/format";
import { Composer } from "./Composer";
import { AssistantCard, PersistedMessage, UserMessage } from "./MessageBubble";

interface ChatViewProps {
  activeKb: KnowledgeBase;
  conversationId: string | null;
  conversation: Conversation | null;
  messages: Message[] | undefined;
  messagesLoading: boolean;
  docTitles: string[];
  stream: ActiveStream | null;
  chatError: ChatErrorState | null;
  status: SystemStatus | undefined;
  onSend: (question: string, baseMessageIds: string[]) => void | Promise<void>;
  onStop: () => void;
  onOpenSidebar: () => void;
  onNewConversation: () => void;
  onOpenDocuments: () => void;
  onDismissError: () => void;
}

function buildSuggestions(docTitles: string[]) {
  const first = docTitles[0];
  const second = docTitles[1] ?? first;
  return [
    {
      icon: BookOpen,
      label: "快速概览",
      prompt: first
        ? `请总结《${first}》的核心内容。`
        : "请概览这份知识库的主要文档，并说明各自的核心主题。",
    },
    {
      icon: ListChecks,
      label: "提炼要点",
      prompt: second
        ? `请提炼《${second}》中最重要的几个要点。`
        : "请提炼知识库中最值得关注的 5 个要点，并为每个要点标注引用。",
    },
    {
      icon: ShieldCheck,
      label: "查找规则",
      prompt: first
        ? `《${first}》中有哪些重要的规则、限制或注意事项？`
        : "知识库中有哪些重要的规则、限制或注意事项？",
    },
  ];
}

function ThreadSkeleton() {
  return (
    <div className="thread-skeleton" aria-label="正在加载对话记录">
      <div className="skeleton-user" />
      <div className="skeleton-card">
        <span />
        <span />
        <span />
        <span />
      </div>
      <div className="skeleton-user short" />
      <div className="skeleton-card">
        <span />
        <span />
        <span />
      </div>
    </div>
  );
}

export function ChatView({
  activeKb,
  conversationId,
  conversation,
  messages,
  messagesLoading,
  docTitles,
  stream,
  chatError,
  status,
  onSend,
  onStop,
  onOpenSidebar,
  onNewConversation,
  onOpenDocuments,
  onDismissError,
}: ChatViewProps) {
  const [input, setInput] = useState("");
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottomRef = useRef(true);
  const [showJump, setShowJump] = useState(false);

  const live =
    stream &&
    stream.kbId === activeKb.id &&
    (stream.conversationId === null || stream.conversationId === conversationId)
      ? stream
      : null;
  const busy = Boolean(live);
  const stopping = live?.stage === "stopping";
  const hasReadyDocs = activeKb.ready_document_count > 0;
  const suggestions = buildSuggestions(docTitles);
  const baseIdSet = live ? new Set(live.baseMessageIds) : null;
  const serverMessages = messages ?? [];
  const visibleMessages = baseIdSet
    ? serverMessages.filter((message) => baseIdSet.has(message.id))
    : serverMessages;
  const errorForThisConversation =
    chatError &&
    chatError.kbId === activeKb.id &&
    chatError.conversationId === conversationId
      ? chatError
      : null;
  const showHero =
    !live && visibleMessages.length === 0 && !messagesLoading;

  useEffect(() => {
    stickToBottomRef.current = true;
    setShowJump(false);
    const frame = window.requestAnimationFrame(() => {
      const element = scrollRef.current;
      if (element) {
        element.scrollTop = element.scrollHeight;
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, [conversationId]);

  useEffect(() => {
    const element = scrollRef.current;
    if (element && stickToBottomRef.current) {
      element.scrollTop = element.scrollHeight;
    }
  }, [visibleMessages.length, live?.content, live?.trace.length, live?.stage, live?.activeTool?.id]);

  const handleScroll = () => {
    const element = scrollRef.current;
    if (!element) {
      return;
    }
    const distance = element.scrollHeight - element.scrollTop - element.clientHeight;
    stickToBottomRef.current = distance < 120;
    setShowJump(distance > 260);
  };

  const jumpToBottom = () => {
    const element = scrollRef.current;
    if (!element) {
      return;
    }
    stickToBottomRef.current = true;
    element.scrollTo({ top: element.scrollHeight, behavior: "smooth" });
  };

  const submit = (preset?: string) => {
    const question = (preset ?? input).trim();
    if (!question || busy || !activeKb) {
      return;
    }
    const baseIds = (messages ?? []).map((message) => message.id);
    setInput("");
    stickToBottomRef.current = true;
    void onSend(question, baseIds);
  };

  const submitForm = (event: FormEvent) => {
    event.preventDefault();
    submit();
  };

  const liveUserMessage: Message | null = live
    ? {
        id: live.userMessageId ?? "live-user-message",
        conversation_id: live.conversationId ?? "",
        role: "user",
        content: live.question,
        status: "completed",
        citations: [],
        trace: [],
        usage: {},
        created_at: live.startedAt,
        updated_at: live.startedAt,
      }
    : null;

  return (
    <section className="view chat-view" aria-label="知识库对话">
      <header className="page-head chat-head">
        <button className="icon-btn mobile-menu-btn" onClick={onOpenSidebar} aria-label="打开导航">
          <Menu size={20} />
        </button>
        <div className="head-title">
          <div className="eyebrow">知识库对话</div>
          <h1 title={conversation?.title ?? "知识问答"}>
            {conversation ? conversation.title : "知识问答"}
          </h1>
        </div>
        <div className="head-actions">
          <div className="head-context">
            <span className="context-kb">
              <span className="context-dot" />
              {activeKb.name}
            </span>
            <span className="context-meta">
              {formatCount(activeKb.ready_document_count)} 篇文档可检索
            </span>
          </div>
          <button
            className="btn btn-dark head-new-chat"
            onClick={onNewConversation}
            disabled={busy}
            title={busy ? "请先停止当前回答" : "开始一个新对话"}
          >
            <Plus size={16} />
            新对话
          </button>
        </div>
      </header>

      <div className="chat-body">
        <div className="chat-scroll" ref={scrollRef} onScroll={handleScroll}>
          {showHero ? (
            <div className="chat-hero">
              <div className="hero-orbit hero-orbit-one" aria-hidden="true" />
              <div className="hero-orbit hero-orbit-two" aria-hidden="true" />
              <div className="hero-copy">
                <div className="hero-eyebrow">
                  <Sparkles size={14} />
                  RAG · 单路向量检索 · 流式 Agent
                </div>
                <h2>
                  让每个回答，
                  <br />
                  <span>都有据可查。</span>
                </h2>
                <p>
                  上传你的文档，AskMyDocs 会切片、向量化并写入 pgvector。提问时，
                  Agent 先检索、再回答，每个结论都能回到原文。
                </p>
              </div>

              {!hasReadyDocs ? (
                <div className="hero-empty-kb">
                  <div className="hero-empty-icon">
                    {activeKb.document_count > 0 ? (
                      <span className="spinner spinner-dark" />
                    ) : (
                      <FileText size={24} />
                    )}
                  </div>
                  <div className="hero-empty-copy">
                    <strong>
                      {activeKb.document_count > 0
                        ? "文档正在解析与建立索引"
                        : "从第一份文档开始"}
                    </strong>
                    <span>
                      {activeKb.document_count > 0
                        ? "切片和向量化完成后，就可以基于这些内容提问了。"
                        : "支持 PDF、DOCX、Markdown、TXT 与 HTML，上传后自动切片入库。"}
                    </span>
                  </div>
                  <button className="btn btn-accent" onClick={onOpenDocuments}>
                    {activeKb.document_count > 0 ? "查看处理进度" : "上传文档"}
                    <ChevronRight size={16} />
                  </button>
                </div>
              ) : (
                <div className="suggestion-grid">
                  {suggestions.map((suggestion) => {
                    const Icon = suggestion.icon;
                    return (
                      <button
                        key={suggestion.label}
                        className="suggestion-card"
                        onClick={() => submit(suggestion.prompt)}
                        disabled={busy}
                      >
                        <span className="suggestion-icon">
                          <Icon size={19} />
                        </span>
                        <span className="suggestion-copy">
                          <strong>{suggestion.label}</strong>
                          <span>{suggestion.prompt}</span>
                        </span>
                        <ChevronRight size={17} className="suggestion-arrow" />
                      </button>
                    );
                  })}
                </div>
              )}

              <div className="hero-stats">
                <span>
                  <b>{formatCount(activeKb.ready_document_count)}</b> 篇文档
                </span>
                <i />
                <span>
                  <b>{formatCount(activeKb.chunk_count)}</b> 个向量片段
                </span>
                <i />
                <span>
                  <b>{status?.embedding_dim ?? "—"}</b> 维 pgvector
                </span>
                <i />
                <span>
                  最多 <b>{status?.agent_max_steps ?? "—"}</b> 轮检索
                </span>
              </div>
              {status?.demo_mode ? (
                <div className="demo-note">
                  <span className="demo-note-tag">DEMO</span>
                  <span>
                    当前为零密钥演示模式：使用哈希向量与摘录式回答，适合体验完整流程。在{" "}
                    <code>.env</code> 中配置真实模型，即可启用语义检索与工具调用 Agent。
                  </span>
                </div>
              ) : null}
            </div>
          ) : (
            <div className="chat-thread">
              {messagesLoading && !live ? (
                <ThreadSkeleton />
              ) : (
                <>
                  {visibleMessages.map((message) => (
                    <PersistedMessage key={message.id} message={message} />
                  ))}
                  {live && liveUserMessage ? (
                    <UserMessage message={liveUserMessage} />
                  ) : null}
                  {live ? (
                    <AssistantCard
                      id="live-answer"
                      content={live.content}
                      status="streaming"
                      citations={live.citations}
                      trace={live.trace}
                      createdAt={live.startedAt}
                      live
                      stage={live.stage}
                      activeTool={live.activeTool}
                      step={live.step}
                      maxSteps={live.maxSteps}
                    />
                  ) : null}
                </>
              )}
            </div>
          )}
        </div>

        {showJump ? (
          <button className="jump-bottom" onClick={jumpToBottom} aria-label="回到最新消息">
            <ArrowDown size={16} />
            回到最新
          </button>
        ) : null}

        <div className="chat-composer-layer">
          <form onSubmit={submitForm} className="chat-composer-form">
            {errorForThisConversation ? (
              <div className="chat-error-banner" role="alert">
                <span className="chat-error-icon">
                  <AlertCircle size={17} />
                </span>
                <div className="chat-error-copy">
                  <strong>这次回答没有完成</strong>
                  <span>{errorForThisConversation.message}</span>
                </div>
                <button
                  type="button"
                  className="icon-btn"
                  onClick={onDismissError}
                  aria-label="关闭错误提示"
                >
                  <X size={16} />
                </button>
              </div>
            ) : null}
            <Composer
              value={input}
              onChange={setInput}
              onSend={() => submit()}
              onStop={onStop}
              onGoDocuments={onOpenDocuments}
              busy={busy}
              stopping={stopping}
              hasReadyDocs={hasReadyDocs}
              maxChars={status?.max_message_chars ?? 4000}
            />
          </form>
        </div>
      </div>
    </section>
  );
}
