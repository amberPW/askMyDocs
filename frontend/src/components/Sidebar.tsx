import { useEffect, useRef, useState } from "react";
import {
  Check,
  ChevronsUpDown,
  FileText,
  MessageSquareText,
  Plus,
  SquarePen,
  Trash2,
  X,
} from "lucide-react";
import type {
  Conversation,
  KnowledgeBase,
  SystemStatus,
} from "../api/types";
import { formatCount, formatRelativeTime } from "../lib/format";

interface SidebarProps {
  open: boolean;
  view: "chat" | "documents";
  kbs: KnowledgeBase[];
  activeKb: KnowledgeBase | null;
  conversations: Conversation[];
  conversationsLoading: boolean;
  activeConversationId: string | null;
  busyConversationId: string | null;
  status: SystemStatus | undefined;
  onCloseMobile: () => void;
  onSelectKb: (kbId: string) => void;
  onCreateKb: () => void;
  onSelectConversation: (conversationId: string) => void;
  onNewConversation: () => void;
  onDeleteConversation: (conversation: Conversation) => void;
  onOpenDocuments: () => void;
}

export function Sidebar({
  open,
  view,
  kbs,
  activeKb,
  conversations,
  conversationsLoading,
  activeConversationId,
  busyConversationId,
  status,
  onCloseMobile,
  onSelectKb,
  onCreateKb,
  onSelectConversation,
  onNewConversation,
  onDeleteConversation,
  onOpenDocuments,
}: SidebarProps) {
  const [kbMenuOpen, setKbMenuOpen] = useState(false);
  const switcherRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!kbMenuOpen) {
      return;
    }
    const onPointerDown = (event: MouseEvent) => {
      if (
        switcherRef.current &&
        event.target instanceof Node &&
        !switcherRef.current.contains(event.target)
      ) {
        setKbMenuOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setKbMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [kbMenuOpen]);

  useEffect(() => {
    setKbMenuOpen(false);
  }, [activeKb?.id]);

  return (
    <aside className={`sidebar ${open ? "is-open" : ""}`} aria-label="主导航">
      <div className="sidebar-glow" aria-hidden="true" />
      <div className="sidebar-top">
        <div className="brand-row">
          <div className="brand-mark" aria-hidden="true">
            A
          </div>
          <div>
            <div className="brand-name">AskMyDocs</div>
            <div className="brand-tagline">有据可查的 AI 知识库</div>
          </div>
          <button
            className="icon-btn sidebar-close"
            onClick={onCloseMobile}
            aria-label="收起侧栏"
          >
            <X size={19} />
          </button>
        </div>

        <div className="kb-switcher" ref={switcherRef}>
          <button
            className="kb-switch-btn"
            onClick={() => setKbMenuOpen((value) => !value)}
            aria-expanded={kbMenuOpen}
            aria-haspopup="listbox"
          >
            <span className="kb-monogram">{activeKb ? activeKb.name.slice(0, 1) : "·"}</span>
            <span className="kb-switch-text">
              <span className="kb-switch-caption">当前知识库</span>
              <span className="kb-switch-name">{activeKb?.name ?? "加载中…"}</span>
            </span>
            <ChevronsUpDown size={16} className="kb-switch-chevron" />
          </button>
          {kbMenuOpen ? (
            <div className="kb-menu" role="listbox" aria-label="切换知识库">
              <div className="kb-menu-caption">你的知识库</div>
              <div className="kb-menu-list">
                {kbs.map((kb) => {
                  const selected = kb.id === activeKb?.id;
                  return (
                    <button
                      key={kb.id}
                      className={`kb-menu-item ${selected ? "selected" : ""}`}
                      role="option"
                      aria-selected={selected}
                      onClick={() => {
                        setKbMenuOpen(false);
                        onSelectKb(kb.id);
                      }}
                    >
                      <span className="kb-menu-dot" />
                      <span className="kb-menu-copy">
                        <span className="kb-menu-name">{kb.name}</span>
                        <span className="kb-menu-meta">
                          {formatCount(kb.ready_document_count)} 篇文档 ·{" "}
                          {formatCount(kb.chunk_count)} 个片段
                        </span>
                      </span>
                      {selected ? <Check size={15} /> : null}
                    </button>
                  );
                })}
              </div>
              <button
                className="kb-menu-create"
                onClick={() => {
                  setKbMenuOpen(false);
                  onCreateKb();
                }}
              >
                <Plus size={16} />
                新建知识库
              </button>
            </div>
          ) : null}
        </div>

        <button
          className="new-chat-btn"
          onClick={() => {
            setKbMenuOpen(false);
            onNewConversation();
          }}
        >
          <SquarePen size={17} />
          <span>新对话</span>
          <span className="new-chat-hint">从文档开始</span>
        </button>
      </div>

      <div className="sidebar-conversations">
        <div className="sidebar-section-label">
          <span>最近对话</span>
          <span className="sidebar-count">{conversations.length}</span>
        </div>
        {conversationsLoading ? (
          <div className="conversation-skeleton" aria-label="正在加载对话">
            <span />
            <span />
            <span />
          </div>
        ) : conversations.length === 0 ? (
          <div className="sidebar-empty">
            <MessageSquareText size={19} />
            <p>还没有对话</p>
            <span>上传文档，从第一个问题开始。</span>
          </div>
        ) : (
          <nav className="conversation-list" aria-label="对话列表">
            {conversations.map((conversation) => {
              const active =
                view === "chat" && conversation.id === activeConversationId;
              const busy = conversation.id === busyConversationId;
              return (
                <div key={conversation.id} className="conversation-row">
                  <button
                    className={`conversation-item ${active ? "active" : ""}`}
                    onClick={() => {
                      setKbMenuOpen(false);
                      onSelectConversation(conversation.id);
                    }}
                    title={conversation.title}
                  >
                    <span className="conversation-icon">
                      {busy ? <span className="mini-spinner" /> : <MessageSquareText size={15} />}
                    </span>
                    <span className="conversation-copy">
                      <span className="conversation-title">{conversation.title}</span>
                      <span className="conversation-time">
                        {busy ? "正在生成回答…" : formatRelativeTime(conversation.updated_at)}
                      </span>
                    </span>
                  </button>
                  <button
                    className="conversation-delete"
                    onClick={() => onDeleteConversation(conversation)}
                    aria-label={`删除对话：${conversation.title}`}
                    title="删除对话"
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              );
            })}
          </nav>
        )}
      </div>

      <div className="sidebar-bottom">
        <button
          className={`docs-nav-btn ${view === "documents" ? "active" : ""}`}
          onClick={() => {
            setKbMenuOpen(false);
            onOpenDocuments();
          }}
        >
          <span className="docs-nav-icon">
            <FileText size={17} />
          </span>
          <span className="docs-nav-copy">
            <span>文档管理</span>
            <small>上传 · 切片 · 索引</small>
          </span>
          <span className="docs-nav-count">{activeKb?.document_count ?? 0}</span>
        </button>
        <div className="sidebar-tech">
          <div className="sidebar-tech-title">
            <span className={`status-dot ${status ? "is-online" : ""}`} />
            {status ? (status.demo_mode ? "演示模式 · 无需密钥" : "模型服务已配置") : "正在连接服务…"}
          </div>
          <div className="sidebar-tech-detail">
            pgvector · {status?.embedding_dim ?? "—"} 维 · 单路余弦检索
          </div>
        </div>
      </div>
    </aside>
  );
}
