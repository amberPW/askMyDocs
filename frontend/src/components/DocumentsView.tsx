import { useRef, useState, type DragEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Clock,
  Database,
  FileText,
  Files,
  Layers,
  Menu,
  RefreshCw,
  Settings,
  Sparkles,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";
import { api } from "../api/client";
import { queryKeys } from "../api/queryKeys";
import type {
  DocumentItem,
  DocumentStatus,
  KnowledgeBase,
  SystemStatus,
} from "../api/types";
import {
  fileKind,
  formatBytes,
  formatCount,
  formatRelativeTime,
} from "../lib/format";
import { ConfirmDialog } from "./Modal";

interface DocumentsViewProps {
  activeKb: KnowledgeBase;
  documents: DocumentItem[] | undefined;
  documentsLoading: boolean;
  status: SystemStatus | undefined;
  notify: (message: string, tone?: "info" | "success" | "error") => void;
  onOpenSidebar: () => void;
  onOpenSettings: () => void;
}

interface UploadTask {
  id: string;
  name: string;
  status: "uploading" | "error";
  error?: string;
}

const STATUS_LABEL: Record<DocumentStatus, string> = {
  queued: "排队处理中",
  processing: "解析与向量化中",
  ready: "可检索",
  failed: "处理失败",
};

function errorText(error: unknown): string {
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return "操作失败，请稍后重试";
}

function extensionLabel(extensions: string[]): string {
  const present = new Set(
    extensions.map((extension) => {
      const normalized = extension.replace(/^\./, "").toLowerCase();
      if (normalized === "markdown") return "md";
      if (normalized === "htm") return "html";
      return normalized;
    }),
  );
  return [
    ["pdf", "PDF"],
    ["docx", "DOCX"],
    ["md", "MD"],
    ["txt", "TXT"],
    ["html", "HTML"],
  ]
    .filter(([key]) => present.has(key))
    .map(([, label]) => label)
    .join(" / ");
}

function kindClass(filename: string): string {
  const kind = fileKind(filename).toLowerCase();
  return ["pdf", "docx", "md", "markdown", "txt", "html", "htm"].includes(kind)
    ? kind === "markdown"
      ? "md"
      : kind === "htm"
        ? "html"
        : kind
    : "file";
}

function DocumentCard({
  document,
  busyAction,
  onReindex,
  onDelete,
}: {
  document: DocumentItem;
  busyAction: boolean;
  onReindex: (document: DocumentItem) => void;
  onDelete: (document: DocumentItem) => void;
}) {
  const processing = document.status === "queued" || document.status === "processing";
  const kind = fileKind(document.filename);
  const ready = document.status === "ready";
  return (
    <article className={`doc-card doc-${document.status}`}>
      <div className="doc-card-head">
        <div className={`file-badge file-${kindClass(document.filename)}`}>
          <FileText size={21} />
          <span>{kind}</span>
        </div>
        <div className="doc-card-title">
          <h3 title={document.title}>{document.title}</h3>
          <p title={document.filename}>{document.filename}</p>
        </div>
        <span className={`doc-status status-${document.status}`}>
          {processing ? (
            <span className="mini-spinner" />
          ) : ready ? (
            <CheckCircle2 size={13} />
          ) : document.status === "failed" ? (
            <AlertCircle size={13} />
          ) : (
            <Clock size={13} />
          )}
          {STATUS_LABEL[document.status]}
        </span>
      </div>

      <div className="doc-card-meta">
        <span>
          <strong>{formatCount(document.chunk_count)}</strong> 个片段
        </span>
        {document.page_count !== null ? (
          <span>
            <strong>{document.page_count}</strong> 页
          </span>
        ) : null}
        <span>{formatBytes(document.size_bytes)}</span>
        <span>{formatRelativeTime(document.created_at)}</span>
      </div>

      {processing ? (
        <div className="doc-progress" aria-label="文档处理进度">
          <span className="doc-progress-bar" />
          <p>
            {document.status === "queued"
              ? "已进入处理队列，马上开始解析…"
              : "正在提取文本、章节切片并写入向量索引…"}
          </p>
        </div>
      ) : null}

      {document.status === "failed" ? (
        <div className="doc-error">
          <AlertCircle size={15} />
          <span>{document.error_message ?? "文档处理失败，请重试。"}</span>
        </div>
      ) : null}

      <div className="doc-card-foot">
        <span className="doc-index-note">
          {ready
            ? "已写入 pgvector 余弦索引"
            : document.status === "failed"
              ? "未写入向量索引"
              : "等待写入向量索引"}
        </span>
        <div className="doc-actions">
          {!processing ? (
            <button
              type="button"
              className="doc-action"
              onClick={() => onReindex(document)}
              disabled={busyAction}
              title={ready ? "重新解析并重建向量索引" : "重试处理该文档"}
            >
              {busyAction ? (
                <span className="mini-spinner" />
              ) : (
                <RefreshCw size={14} />
              )}
              {ready ? "重建索引" : "重试"}
            </button>
          ) : null}
          <button
            type="button"
            className="doc-action doc-action-danger"
            onClick={() => onDelete(document)}
            disabled={processing || busyAction}
            title={processing ? "文档处理中，暂不能删除" : "删除文档及其向量片段"}
          >
            <Trash2 size={14} />
            删除
          </button>
        </div>
      </div>
    </article>
  );
}

export function DocumentsView({
  activeKb,
  documents,
  documentsLoading,
  status,
  notify,
  onOpenSidebar,
  onOpenSettings,
}: DocumentsViewProps) {
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const dragDepthRef = useRef(0);
  const [dragging, setDragging] = useState(false);
  const [uploads, setUploads] = useState<UploadTask[]>([]);
  const [reindexingId, setReindexingId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<DocumentItem | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  const allowedExtensions = status?.allowed_extensions ?? [
    ".pdf",
    ".docx",
    ".md",
    ".markdown",
    ".txt",
    ".html",
    ".htm",
  ];
  const maxUploadMb = status?.max_upload_mb ?? 20;
  const kbId = activeKb.id;
  const processingCount = (documents ?? []).filter(
    (document) => document.status === "queued" || document.status === "processing",
  ).length;

  const refreshDocuments = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.documents(kbId) }),
      queryClient.invalidateQueries({ queryKey: queryKeys.kbs }),
    ]);
  };

  const uploadFiles = async (fileList: FileList | File[]) => {
    const incoming = Array.from(fileList);
    if (incoming.length === 0) {
      return;
    }
    const accepted: File[] = [];
    for (const file of incoming) {
      const dot = file.name.lastIndexOf(".");
      const extension = dot === -1 ? "" : file.name.slice(dot).toLowerCase();
      if (!allowedExtensions.includes(extension)) {
        notify(`「${file.name}」格式不支持，请上传 ${extensionLabel(allowedExtensions)} 文件`, "error");
        continue;
      }
      if (file.size > maxUploadMb * 1024 * 1024) {
        notify(`「${file.name}」超过 ${maxUploadMb} MB 的大小限制`, "error");
        continue;
      }
      if (file.size === 0) {
        notify(`「${file.name}」是空文件，无法上传`, "error");
        continue;
      }
      accepted.push(file);
    }
    if (accepted.length === 0) {
      return;
    }
    const stamp = Date.now();
    const tasks: UploadTask[] = accepted.map((file, index) => ({
      id: `${stamp}-${index}-${file.name}`,
      name: file.name,
      status: "uploading",
    }));
    setUploads((current) => [...current, ...tasks]);

    let uploadedCount = 0;
    await Promise.all(
      accepted.map(async (file, index) => {
        const task = tasks[index];
        try {
          await api.uploadDocument(kbId, file);
          uploadedCount += 1;
          setUploads((current) => current.filter((item) => item.id !== task.id));
        } catch (error) {
          const message = errorText(error);
          setUploads((current) =>
            current.map((item) =>
              item.id === task.id ? { ...item, status: "error", error: message } : item,
            ),
          );
          notify(`「${file.name}」上传失败：${message}`, "error");
        }
      }),
    );
    if (uploadedCount > 0) {
      notify(
        uploadedCount === 1
          ? "文档已上传，正在后台解析与向量化"
          : `已上传 ${uploadedCount} 个文档，正在后台解析与向量化`,
        "success",
      );
    }
    await refreshDocuments();
  };

  const openPicker = () => inputRef.current?.click();

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    dragDepthRef.current = 0;
    setDragging(false);
    if (event.dataTransfer.files.length > 0) {
      void uploadFiles(event.dataTransfer.files);
    }
  };

  const onReindex = async (document: DocumentItem) => {
    setReindexingId(document.id);
    try {
      await api.reindexDocument(document.id);
      notify(`已开始重新处理「${document.title}」`, "success");
      await refreshDocuments();
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setReindexingId(null);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) {
      return;
    }
    setDeleteBusy(true);
    try {
      await api.deleteDocument(deleteTarget.id);
      notify(`已删除「${deleteTarget.title}」及其向量片段`, "success");
      setDeleteTarget(null);
      await refreshDocuments();
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setDeleteBusy(false);
    }
  };

  const docs = documents ?? [];

  return (
    <section className="view docs-view" aria-label="文档管理">
      <header className="page-head docs-head">
        <button className="icon-btn mobile-menu-btn" onClick={onOpenSidebar} aria-label="打开导航">
          <Menu size={20} />
        </button>
        <div className="head-title">
          <div className="eyebrow">知识库 / 索引</div>
          <h1>文档与向量索引</h1>
          <p className="head-sub">把资料变成可检索、可引用的证据。</p>
        </div>
        <div className="head-actions">
          <button type="button" className="btn btn-ghost" onClick={onOpenSettings}>
            <Settings size={16} />
            知识库设置
          </button>
        </div>
      </header>

      <div className="docs-scroll">
        <div className="docs-inner">
          <div className="stat-grid">
            <div className="stat-card">
              <div className="stat-icon stat-icon-green">
                <Files size={19} />
              </div>
              <div className="stat-copy">
                <span className="stat-label">知识库文档</span>
                <div className="stat-value">
                  {formatCount(activeKb.ready_document_count)}
                  <small> / {formatCount(activeKb.document_count)} 篇可检索</small>
                </div>
                <span className="stat-foot">
                  {processingCount > 0
                    ? `${processingCount} 篇正在处理，页面会自动刷新`
                    : `支持 ${extensionLabel(allowedExtensions)}`}
                </span>
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-icon stat-icon-terra">
                <Layers size={19} />
              </div>
              <div className="stat-copy">
                <span className="stat-label">向量片段</span>
                <div className="stat-value">{formatCount(activeKb.chunk_count)}</div>
                <span className="stat-foot">
                  窗口 {status?.chunk_size ?? "—"} 字符 · 重叠 {status?.chunk_overlap ?? "—"} 字符
                </span>
              </div>
            </div>
            <div className="stat-card stat-card-dark">
              <div className="stat-icon stat-icon-light">
                <Database size={19} />
              </div>
              <div className="stat-copy">
                <span className="stat-label">单路向量索引</span>
                <div className="stat-value stat-value-mono">
                  pgvector <em>cosine</em>
                </div>
                <span className="stat-foot">
                  HNSW · {status?.embedding_dim ?? "—"} 维 · TOP {status?.retrieval_top_k ?? "—"}
                </span>
              </div>
            </div>
          </div>

          <div className="pipeline-strip" aria-label="文档处理流程">
            <div className="pipeline-title">
              <Sparkles size={15} />
              入库流水线
            </div>
            <div className="pipeline-steps">
              <span>
                <b>01</b> 解析文本与章节
              </span>
              <ArrowRight size={14} />
              <span>
                <b>02</b> 按窗口重叠切片
              </span>
              <ArrowRight size={14} />
              <span>
                <b>03</b> 向量化写入 pgvector
              </span>
            </div>
            <span className="pipeline-model" title={status?.embedding_model}>
              {status?.embedding_model ?? "embedding model"}
            </span>
          </div>

          <div
            className={`upload-zone ${dragging ? "is-dragging" : ""}`}
            onClick={openPicker}
            onDragEnter={(event) => {
              event.preventDefault();
              dragDepthRef.current += 1;
              setDragging(true);
            }}
            onDragOver={(event) => {
              event.preventDefault();
              event.dataTransfer.dropEffect = "copy";
            }}
            onDragLeave={(event) => {
              event.preventDefault();
              dragDepthRef.current -= 1;
              if (dragDepthRef.current <= 0) {
                dragDepthRef.current = 0;
                setDragging(false);
              }
            }}
            onDrop={onDrop}
          >
            <input
              ref={inputRef}
              className="sr-only"
              type="file"
              multiple
              accept={allowedExtensions.join(",")}
              onChange={(event) => {
                if (event.target.files && event.target.files.length > 0) {
                  void uploadFiles(event.target.files);
                }
                event.target.value = "";
              }}
            />
            <div className="upload-illustration" aria-hidden="true">
              <span className="upload-paper upload-paper-back" />
              <span className="upload-paper upload-paper-front" />
              <span className="upload-cloud">
                <UploadCloud size={24} />
              </span>
            </div>
            <div className="upload-copy">
              <strong>{dragging ? "松开鼠标，开始上传" : "把文档拖到这里，或点击上传"}</strong>
              <p>
                支持 {extensionLabel(allowedExtensions)} · 单个文件不超过 {maxUploadMb} MB
                · 可批量上传
              </p>
            </div>
            <button
              type="button"
              className="btn btn-outline upload-pick"
              onClick={(event) => {
                event.stopPropagation();
                openPicker();
              }}
            >
              <UploadCloud size={16} />
              选择文件
            </button>
          </div>

          {uploads.length > 0 ? (
            <div className="upload-tasks" aria-live="polite">
              {uploads.map((task) => (
                <div
                  key={task.id}
                  className={`upload-task ${task.status === "error" ? "has-error" : ""}`}
                >
                  {task.status === "uploading" ? (
                    <span className="mini-spinner" />
                  ) : (
                    <AlertCircle size={15} />
                  )}
                  <span className="upload-task-name">{task.name}</span>
                  <span className="upload-task-state">
                    {task.status === "uploading" ? "正在上传…" : task.error ?? "上传失败"}
                  </span>
                  {task.status === "error" ? (
                    <button
                      type="button"
                      className="icon-btn icon-btn-small"
                      onClick={() =>
                        setUploads((current) => current.filter((item) => item.id !== task.id))
                      }
                      aria-label={`移除 ${task.name} 的错误提示`}
                    >
                      <X size={14} />
                    </button>
                  ) : null}
                </div>
              ))}
            </div>
          ) : null}

          <div className="docs-list-head">
            <div>
              <h2>知识库文档</h2>
              <span className="docs-list-count">{docs.length} 篇</span>
            </div>
            {processingCount > 0 ? (
              <span className="docs-refresh-note">
                <span className="mini-spinner" />
                正在处理 {processingCount} 篇文档
              </span>
            ) : null}
          </div>

          {documentsLoading && !documents ? (
            <div className="doc-grid" aria-label="正在加载文档">
              <div className="doc-skeleton" />
              <div className="doc-skeleton" />
            </div>
          ) : docs.length === 0 ? (
            <div className="docs-empty">
              <div className="empty-stack" aria-hidden="true">
                <span />
                <span />
                <span>
                  <FileText size={26} />
                </span>
              </div>
              <h3>知识库还没有文档</h3>
              <p>
                上传 PDF、DOCX、Markdown、TXT 或 HTML 文件。AskMyDocs 会提取文本、
                按章节与页面切片，并将向量写入 pgvector。
              </p>
              <button type="button" className="btn btn-primary" onClick={openPicker}>
                <UploadCloud size={16} />
                上传第一份文档
              </button>
            </div>
          ) : (
            <div className="doc-grid">
              {docs.map((document) => (
                <DocumentCard
                  key={document.id}
                  document={document}
                  busyAction={
                    reindexingId === document.id || deleteBusy
                  }
                  onReindex={(item) => void onReindex(item)}
                  onDelete={setDeleteTarget}
                />
              ))}
            </div>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={deleteTarget !== null}
        title="删除这份文档？"
        description={
          deleteTarget
            ? `「${deleteTarget.title}」的原始文件、${deleteTarget.chunk_count} 个向量片段以及相关索引都会被删除，已生成的对话记录不受影响。此操作无法撤销。`
            : ""
        }
        confirmLabel="删除文档"
        busy={deleteBusy}
        onClose={() => {
          if (!deleteBusy) {
            setDeleteTarget(null);
          }
        }}
        onConfirm={() => void confirmDelete()}
      />
    </section>
  );
}
