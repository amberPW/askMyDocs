import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, FilePlus2, RefreshCw } from "lucide-react";
import { api } from "./api/client";
import { queryKeys } from "./api/queryKeys";
import type {
  Conversation,
  KnowledgeBase,
} from "./api/types";
import { ChatView } from "./components/ChatView";
import { DocumentsView } from "./components/DocumentsView";
import {
  CreateKbDialog,
  KbSettingsDialog,
} from "./components/KnowledgeBaseDialogs";
import { ConfirmDialog } from "./components/Modal";
import { Sidebar } from "./components/Sidebar";
import { Toasts, type ToastItem, type ToastTone } from "./components/Toasts";
import { useChatStream } from "./hooks/useChatStream";

const LS_ACTIVE_KB = "askmydocs.activeKb";
const LS_VIEW = "askmydocs.view";
const conversationKey = (kbId: string) => `askmydocs.conversation.${kbId}`;

function readStorage(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStorage(key: string, value: string | null): void {
  try {
    if (value === null) {
      window.localStorage.removeItem(key);
    } else {
      window.localStorage.setItem(key, value);
    }
  } catch {
    // Private browsing or a restricted WebView may disable localStorage.
  }
}

type KbDialogState =
  | { mode: "create" }
  | { mode: "settings"; kbId: string }
  | null;

function BootScreen({ label = "正在打开知识库…" }: { label?: string }) {
  return (
    <div className="boot-screen">
      <div className="boot-brand">
        <span className="brand-mark" aria-hidden="true">
          A
        </span>
        <div>
          <div className="boot-name">AskMyDocs</div>
          <div className="boot-label">{label}</div>
        </div>
      </div>
      <div className="boot-progress" aria-hidden="true">
        <span />
      </div>
    </div>
  );
}

function BootError({
  message,
  onRetry,
}: {
  message: string;
  onRetry: () => void;
}) {
  return (
    <div className="boot-screen">
      <div className="boot-error-card">
        <div className="boot-error-icon">
          <AlertCircle size={24} />
        </div>
        <div className="eyebrow">CONNECTION ERROR</div>
        <h1>暂时无法连接 AskMyDocs</h1>
        <p>{message}</p>
        <p className="boot-error-hint">
          请确认 PostgreSQL（含 pgvector）与后端服务已启动，然后重新尝试。
        </p>
        <button type="button" className="btn btn-primary" onClick={onRetry}>
          <RefreshCw size={16} />
          重新加载
        </button>
      </div>
    </div>
  );
}

export default function App() {
  const queryClient = useQueryClient();

  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const notify = useCallback(
    (message: string, tone: ToastTone = "info") => {
      const id =
        typeof crypto.randomUUID === "function"
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
      setToasts((current) => [...current.slice(-3), { id, message, tone }]);
      window.setTimeout(
        () => setToasts((current) => current.filter((toast) => toast.id !== id)),
        tone === "error" ? 6500 : 4200,
      );
    },
    [],
  );
  const dismissToast = useCallback((id: string) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const [activeKbId, setActiveKbId] = useState<string | null>(() =>
    readStorage(LS_ACTIVE_KB),
  );
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [view, setView] = useState<"chat" | "documents">(() =>
    readStorage(LS_VIEW) === "documents" ? "documents" : "chat",
  );
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [kbDialog, setKbDialog] = useState<KbDialogState>(null);
  const [deleteConversationTarget, setDeleteConversationTarget] =
    useState<Conversation | null>(null);
  const [deleteConversationBusy, setDeleteConversationBusy] = useState(false);
  const hydratedKbRef = useRef<string | null>(null);

  const statusQuery = useQuery({
    queryKey: queryKeys.status,
    queryFn: api.getStatus,
    staleTime: 60_000,
    retry: 0,
  });
  const kbsQuery = useQuery({
    queryKey: queryKeys.kbs,
    queryFn: api.listKbs,
    retry: 1,
  });
  const kbs = kbsQuery.data ?? [];
  const activeKb = kbs.find((kb) => kb.id === activeKbId) ?? null;

  const docsQuery = useQuery({
    queryKey: queryKeys.documents(activeKbId ?? "none"),
    queryFn: () => api.listDocuments(activeKbId as string),
    enabled: Boolean(activeKbId),
    refetchInterval: (query) =>
      query.state.data?.some(
        (document) =>
          document.status === "queued" || document.status === "processing",
      )
        ? 1200
        : false,
  });
  const conversationsQuery = useQuery({
    queryKey: queryKeys.conversations(activeKbId ?? "none"),
    queryFn: () => api.listConversations(activeKbId as string),
    enabled: Boolean(activeKbId),
  });
  const messagesQuery = useQuery({
    queryKey: queryKeys.messages(activeConversationId ?? "none"),
    queryFn: () => api.listMessages(activeConversationId as string),
    enabled: Boolean(activeConversationId),
  });

  // Ensure a valid active knowledge base is selected after loading from storage.
  useEffect(() => {
    const list = kbsQuery.data;
    if (!list) {
      return;
    }
    if (list.length === 0) {
      if (activeKbId !== null) {
        setActiveKbId(null);
        setActiveConversationId(null);
      }
      return;
    }
    if (activeKbId && list.some((kb) => kb.id === activeKbId)) {
      return;
    }
    const stored = readStorage(LS_ACTIVE_KB);
    const next = list.find((kb) => kb.id === stored) ?? list[0];
    setActiveKbId(next.id);
    writeStorage(LS_ACTIVE_KB, next.id);
    setActiveConversationId(readStorage(conversationKey(next.id)));
  }, [kbsQuery.data, activeKbId]);

  // Restore the last opened conversation once per knowledge base switch.
  useEffect(() => {
    if (!activeKbId || !activeKb) {
      return;
    }
    if (hydratedKbRef.current === activeKbId) {
      return;
    }
    hydratedKbRef.current = activeKbId;
    const saved = readStorage(conversationKey(activeKbId));
    setActiveConversationId(saved);
  }, [activeKbId, activeKb]);

  // Drop a restored conversation id if it no longer exists on the server.
  useEffect(() => {
    if (!activeConversationId || !activeKbId) {
      return;
    }
    const data = conversationsQuery.data;
    if (!data || conversationsQuery.isFetching) {
      return;
    }
    if (!data.some((conversation) => conversation.id === activeConversationId)) {
      setActiveConversationId(null);
      writeStorage(conversationKey(activeKbId), null);
    }
  }, [
    activeConversationId,
    activeKbId,
    conversationsQuery.data,
    conversationsQuery.isFetching,
  ]);

  // Refresh knowledge-base counters whenever background ingestion settles.
  useEffect(() => {
    const docs = docsQuery.data;
    if (!docs || !activeKbId) {
      return;
    }
    const hasPending = docs.some(
      (document) =>
        document.status === "queued" || document.status === "processing",
    );
    if (!hasPending) {
      void queryClient.invalidateQueries({ queryKey: queryKeys.kbs });
    }
  }, [docsQuery.data, activeKbId, queryClient]);

  const handleConversationCreated = useCallback(
    (conversation: Conversation) => {
      setActiveKbId(conversation.kb_id);
      writeStorage(LS_ACTIVE_KB, conversation.kb_id);
      setActiveConversationId(conversation.id);
      writeStorage(conversationKey(conversation.kb_id), conversation.id);
      setView("chat");
      writeStorage(LS_VIEW, "chat");
      queryClient.setQueryData<Conversation[]>(
        queryKeys.conversations(conversation.kb_id),
        (current) => [
          conversation,
          ...(current ?? []).filter((item) => item.id !== conversation.id),
        ],
      );
      void queryClient.invalidateQueries({
        queryKey: queryKeys.conversations(conversation.kb_id),
      });
    },
    [queryClient],
  );

  const chat = useChatStream({
    kbId: activeKbId,
    conversationId: activeConversationId,
    onConversationCreated: handleConversationCreated,
    notify,
  });
  const busy = Boolean(chat.stream);

  const selectKb = (kbId: string) => {
    if (busy) {
      notify("请先停止当前回答，再切换知识库", "info");
      return;
    }
    if (kbId === activeKbId) {
      setSidebarOpen(false);
      return;
    }
    setActiveKbId(kbId);
    writeStorage(LS_ACTIVE_KB, kbId);
    setActiveConversationId(readStorage(conversationKey(kbId)));
    setSidebarOpen(false);
    chat.clearError();
  };

  const selectConversation = (conversationId: string) => {
    if (busy) {
      // If generation is running in this very conversation (for example after
      // the user checked the documents tab), simply return to watch/stop it.
      if (chat.stream?.conversationId === conversationId) {
        setView("chat");
        writeStorage(LS_VIEW, "chat");
        setSidebarOpen(false);
        return;
      }
      notify("回答正在生成中，请先停止当前回答再切换对话", "info");
      return;
    }
    if (!activeKbId) {
      return;
    }
    setActiveConversationId(conversationId);
    writeStorage(conversationKey(activeKbId), conversationId);
    setView("chat");
    writeStorage(LS_VIEW, "chat");
    setSidebarOpen(false);
    chat.clearError();
  };

  const startNewConversation = () => {
    if (busy) {
      notify("请先停止当前回答，再开始新对话", "info");
      return;
    }
    if (activeKbId) {
      writeStorage(conversationKey(activeKbId), null);
    }
    setActiveConversationId(null);
    setView("chat");
    writeStorage(LS_VIEW, "chat");
    setSidebarOpen(false);
    chat.clearError();
  };

  const openDocuments = () => {
    setView("documents");
    writeStorage(LS_VIEW, "documents");
    setSidebarOpen(false);
  };

  const requestDeleteConversation = (conversation: Conversation) => {
    if (chat.stream?.conversationId === conversation.id) {
      notify("正在生成回答的对话暂时不能删除，请先停止回答", "info");
      return;
    }
    setDeleteConversationTarget(conversation);
  };

  const confirmDeleteConversation = async () => {
    const target = deleteConversationTarget;
    if (!target) {
      return;
    }
    setDeleteConversationBusy(true);
    try {
      await api.deleteConversation(target.id);
      if (activeConversationId === target.id) {
        setActiveConversationId(null);
        writeStorage(conversationKey(target.kb_id), null);
        chat.clearError();
      }
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: queryKeys.conversations(target.kb_id),
        }),
        queryClient.invalidateQueries({ queryKey: queryKeys.kbs }),
      ]);
      notify(`已删除对话「${target.title}」`, "success");
      setDeleteConversationTarget(null);
    } catch (error) {
      notify(error instanceof Error ? error.message : "删除对话失败", "error");
    } finally {
      setDeleteConversationBusy(false);
    }
  };

  const handleKbCreated = (created: KnowledgeBase) => {
    queryClient.setQueryData<KnowledgeBase[]>(queryKeys.kbs, (current) =>
      current
        ? [...current.filter((kb) => kb.id !== created.id), created]
        : [created],
    );
    setActiveKbId(created.id);
    writeStorage(LS_ACTIVE_KB, created.id);
    writeStorage(conversationKey(created.id), null);
    setActiveConversationId(null);
    setView("chat");
    writeStorage(LS_VIEW, "chat");
    chat.clearError();
    void queryClient.invalidateQueries({ queryKey: queryKeys.kbs });
  };

  const handleKbDeleted = (deletedId: string) => {
    queryClient.setQueryData<KnowledgeBase[]>(queryKeys.kbs, (current) =>
      current?.filter((kb) => kb.id !== deletedId),
    );
    if (activeKbId === deletedId) {
      setActiveKbId(null);
      setActiveConversationId(null);
      setView("chat");
      writeStorage(LS_VIEW, "chat");
      chat.clearError();
      void queryClient.invalidateQueries({ queryKey: queryKeys.kbs });
    }
  };

  if (kbsQuery.isPending) {
    return <BootScreen />;
  }

  if (kbsQuery.isError && !kbsQuery.data) {
    return (
      <BootError
        message={
          kbsQuery.error instanceof Error
            ? kbsQuery.error.message
            : "后端服务暂时不可用"
        }
        onRetry={() => void kbsQuery.refetch()}
      />
    );
  }

  const dialogKb =
    kbDialog?.mode === "settings"
      ? (kbs.find((kb) => kb.id === kbDialog.kbId) ?? null)
      : null;
  const loadingConversation = Boolean(activeConversationId) && messagesQuery.isPending;

  return (
    <div className={`app-shell ${sidebarOpen ? "sidebar-open" : ""}`}>
      <Sidebar
        open={sidebarOpen}
        view={view}
        kbs={kbs}
        activeKb={activeKb}
        conversations={conversationsQuery.data ?? []}
        conversationsLoading={
          Boolean(activeKbId) &&
          conversationsQuery.isPending &&
          !conversationsQuery.data
        }
        activeConversationId={activeConversationId}
        busyConversationId={chat.stream?.conversationId ?? null}
        status={statusQuery.data}
        onCloseMobile={() => setSidebarOpen(false)}
        onSelectKb={selectKb}
        onCreateKb={() => setKbDialog({ mode: "create" })}
        onSelectConversation={selectConversation}
        onNewConversation={startNewConversation}
        onDeleteConversation={requestDeleteConversation}
        onOpenDocuments={openDocuments}
      />
      <button
        className="sidebar-scrim"
        onClick={() => setSidebarOpen(false)}
        aria-label="关闭导航遮罩"
        aria-hidden={!sidebarOpen}
        tabIndex={sidebarOpen ? 0 : -1}
      />

      <main className="app-main">
        {!activeKb ? (
          <div className="no-kb-screen">
            <div className="no-kb-mark">
              <FilePlus2 size={26} />
            </div>
            <div className="eyebrow">GET STARTED</div>
            <h1>创建你的第一个知识库</h1>
            <p>把散落的文档变成可检索、能引用、会流式回答的知识工作台。</p>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => setKbDialog({ mode: "create" })}
            >
              <FilePlus2 size={16} />
              新建知识库
            </button>
          </div>
        ) : view === "chat" ? (
          <ChatView
            key={activeKb.id}
            activeKb={activeKb}
            conversationId={activeConversationId}
            conversation={
              (conversationsQuery.data ?? []).find(
                (conversation) => conversation.id === activeConversationId,
              ) ?? null
            }
            messages={messagesQuery.data}
            messagesLoading={loadingConversation}
            docTitles={(docsQuery.data ?? [])
              .filter((document) => document.status === "ready")
              .map((document) => document.title)}
            stream={chat.stream}
            chatError={chat.chatError}
            status={statusQuery.data}
            onSend={chat.start}
            onStop={() => void chat.stop()}
            onOpenSidebar={() => setSidebarOpen(true)}
            onNewConversation={startNewConversation}
            onOpenDocuments={openDocuments}
            onDismissError={chat.dismissError}
          />
        ) : (
          <DocumentsView
            key={activeKb.id}
            activeKb={activeKb}
            documents={docsQuery.data}
            documentsLoading={docsQuery.isPending && Boolean(activeKbId)}
            status={statusQuery.data}
            notify={notify}
            onOpenSidebar={() => setSidebarOpen(true)}
            onOpenSettings={() =>
              setKbDialog({ mode: "settings", kbId: activeKb.id })
            }
          />
        )}
      </main>

      <Toasts toasts={toasts} onDismiss={dismissToast} />

      <CreateKbDialog
        open={kbDialog?.mode === "create"}
        onClose={() => setKbDialog(null)}
        onCreated={handleKbCreated}
        notify={notify}
      />
      <KbSettingsDialog
        open={kbDialog?.mode === "settings" && Boolean(dialogKb)}
        knowledgeBase={dialogKb}
        canDelete={kbs.length > 1 && !busy}
        deleteHint={
          busy
            ? "回答正在生成中，请先停止生成，再删除知识库。"
            : "至少保留一个知识库。可以重命名，或先新建另一个知识库。"
        }
        onClose={() => setKbDialog(null)}
        onDeleted={handleKbDeleted}
        notify={notify}
      />
      <ConfirmDialog
        open={deleteConversationTarget !== null}
        title="删除这段对话？"
        description={
          deleteConversationTarget
            ? `「${deleteConversationTarget.title}」中的全部提问、回答与引用记录都会被删除，且无法恢复。`
            : ""
        }
        confirmLabel="删除对话"
        busy={deleteConversationBusy}
        onClose={() => {
          if (!deleteConversationBusy) {
            setDeleteConversationTarget(null);
          }
        }}
        onConfirm={() => void confirmDeleteConversation()}
      />
    </div>
  );
}
