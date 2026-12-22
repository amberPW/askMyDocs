import type {
  Conversation,
  DocumentItem,
  KnowledgeBase,
  Message,
  StreamEvent,
  StreamEventName,
  SystemStatus,
} from "./types";
import { SSEParser } from "../lib/sse";

const API_BASE = (import.meta.env.VITE_API_BASE || "/api").replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function readErrorDetail(response: Response): Promise<string> {
  try {
    const payload: unknown = await response.json();
    if (payload && typeof payload === "object" && "detail" in payload) {
      const detail = (payload as { detail: unknown }).detail;
      if (typeof detail === "string") {
        return detail;
      }
      if (Array.isArray(detail)) {
        return detail
          .map((item) =>
            item && typeof item === "object" && "msg" in item
              ? String((item as { msg: unknown }).msg)
              : String(item),
          )
          .join("；");
      }
    }
  } catch {
    // Non-JSON error body: fall through to a status-based message.
  }
  if (response.status === 413) {
    return "文件过大，超出了上传大小限制";
  }
  return `请求失败（HTTP ${response.status}）`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiError("无法连接后端服务，请确认服务已启动", 0);
  }
  if (!response.ok) {
    throw new ApiError(await readErrorDetail(response), response.status);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

function jsonInit(method: string, body?: unknown): RequestInit {
  return {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  };
}

const STREAM_EVENT_NAMES = new Set<StreamEventName>([
  "run.started",
  "agent.step",
  "tool.started",
  "tool.completed",
  "message.delta",
  "message.reset",
  "citations",
  "run.completed",
  "run.stopped",
  "run.error",
]);

export async function streamMessage(
  conversationId: string,
  content: string,
  signal: AbortSignal,
  onEvent: (event: StreamEvent) => void,
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/conversations/${conversationId}/messages`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ content }),
      signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiError("无法连接后端服务，请确认服务已启动", 0);
  }
  if (!response.ok) {
    throw new ApiError(await readErrorDetail(response), response.status);
  }
  if (!response.body) {
    throw new ApiError("当前浏览器不支持流式响应", 0);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  const parser = new SSEParser();
  const handleFrames = (frames: ReturnType<SSEParser["feed"]>) => {
    for (const frame of frames) {
      if (!STREAM_EVENT_NAMES.has(frame.event as StreamEventName)) {
        continue;
      }
      if (frame.data.trim() === "[DONE]") {
        continue;
      }
      try {
        const data: unknown = JSON.parse(frame.data);
        onEvent({ type: frame.event as StreamEventName, data } as StreamEvent);
      } catch {
        // Ignore malformed frames rather than corrupting stream state.
      }
    }
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      handleFrames(parser.feed(decoder.decode(value, { stream: true })));
    }
    handleFrames(parser.feed(decoder.decode()));
    handleFrames(parser.finish());
  } finally {
    reader.releaseLock();
  }
}

export const api = {
  getStatus: () => request<SystemStatus>("/status"),

  listKbs: () => request<KnowledgeBase[]>("/kbs"),
  createKb: (payload: { name: string; description: string }) =>
    request<KnowledgeBase>("/kbs", jsonInit("POST", payload)),
  updateKb: (kbId: string, payload: { name?: string; description?: string }) =>
    request<KnowledgeBase>(`/kbs/${kbId}`, jsonInit("PATCH", payload)),
  deleteKb: (kbId: string) => request<void>(`/kbs/${kbId}`, { method: "DELETE" }),

  listDocuments: (kbId: string) => request<DocumentItem[]>(`/kbs/${kbId}/documents`),
  uploadDocument: (kbId: string, file: File) => {
    const body = new FormData();
    body.append("file", file, file.name);
    return request<DocumentItem>(`/kbs/${kbId}/documents`, { method: "POST", body });
  },
  reindexDocument: (documentId: string) =>
    request<DocumentItem>(`/documents/${documentId}/reindex`, { method: "POST" }),
  deleteDocument: (documentId: string) =>
    request<void>(`/documents/${documentId}`, { method: "DELETE" }),

  listConversations: (kbId: string) =>
    request<Conversation[]>(`/kbs/${kbId}/conversations`),
  createConversation: (kbId: string, title?: string) =>
    request<Conversation>(
      `/kbs/${kbId}/conversations`,
      jsonInit("POST", title ? { title } : {}),
    ),
  renameConversation: (conversationId: string, title: string) =>
    request<Conversation>(
      `/conversations/${conversationId}`,
      jsonInit("PATCH", { title }),
    ),
  deleteConversation: (conversationId: string) =>
    request<void>(`/conversations/${conversationId}`, { method: "DELETE" }),
  listMessages: (conversationId: string) =>
    request<Message[]>(`/conversations/${conversationId}/messages`),
  cancelRun: (runId: string) =>
    request<{ cancelled: boolean }>(`/runs/${runId}/cancel`, { method: "POST" }),
};
