export type DocumentStatus = "queued" | "processing" | "ready" | "failed";
export type MessageStatus = "completed" | "streaming" | "stopped" | "failed";

export interface KnowledgeBase {
  id: string;
  name: string;
  description: string;
  document_count: number;
  ready_document_count: number;
  chunk_count: number;
  conversation_count: number;
  created_at: string;
  updated_at: string;
}

export interface DocumentItem {
  id: string;
  kb_id: string;
  filename: string;
  title: string;
  mime_type: string;
  size_bytes: number;
  status: DocumentStatus;
  error_message: string | null;
  page_count: number | null;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface Conversation {
  id: string;
  kb_id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface Citation {
  citation_no: number;
  chunk_id: string;
  document_id: string;
  document_title: string;
  locator: string;
  section: string | null;
  page_start: number | null;
  page_end: number | null;
  quote: string;
  score: number;
}

export interface TraceStep {
  step: number;
  tool: string;
  query: string;
  top_k: number;
  result_count: number;
  citation_nos: number[];
  duration_ms: number;
  error?: string | null;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  status: MessageStatus;
  citations: Citation[];
  trace: TraceStep[];
  usage: Record<string, number>;
  created_at: string;
  updated_at: string;
}

export interface SystemStatus {
  app_name: string;
  version: string;
  demo_mode: boolean;
  llm_provider: string;
  llm_model: string;
  embedding_provider: string;
  embedding_model: string;
  embedding_dim: number;
  chunk_size: number;
  chunk_overlap: number;
  retrieval_strategy: string;
  retrieval_top_k: number;
  agent_max_steps: number;
  allowed_extensions: string[];
  max_upload_mb: number;
  max_message_chars: number;
}

export interface RunStartedData {
  run_id: string;
  conversation_id: string;
  user_message_id: string;
  assistant_message_id: string;
}

export interface AgentStepData {
  step: number;
  max_steps: number;
  final?: boolean;
}

export interface ToolStartedData {
  id: string;
  name: string;
  step: number;
  query: string;
  top_k: number;
}

export interface ToolCompletedData {
  id: string;
  name: string;
  step: number;
  query: string;
  top_k: number;
  result_count: number;
  citations: Citation[];
  duration_ms: number;
  error?: string | null;
  trace: TraceStep;
}

export interface MessageDeltaData {
  delta: string;
  step?: number;
}

export interface CitationsData {
  citations: Citation[];
}

export interface RunCompletedData {
  run_id: string;
  conversation_id: string;
  message_id: string;
  status: string;
  usage: Record<string, number>;
  citation_count: number;
}

export interface RunStoppedData {
  run_id: string;
  conversation_id: string;
  message_id: string;
  status: string;
}

export interface RunErrorData {
  code: string;
  message: string;
}

export interface StreamEventMap {
  "run.started": RunStartedData;
  "agent.step": AgentStepData;
  "tool.started": ToolStartedData;
  "tool.completed": ToolCompletedData;
  "message.delta": MessageDeltaData;
  "message.reset": { reason: string };
  citations: CitationsData;
  "run.completed": RunCompletedData;
  "run.stopped": RunStoppedData;
  "run.error": RunErrorData;
}

export type StreamEventName = keyof StreamEventMap;
export type StreamEvent = {
  [K in StreamEventName]: { type: K; data: StreamEventMap[K] };
}[StreamEventName];

export type StreamStage = "connecting" | "thinking" | "searching" | "writing" | "stopping";

export interface LocalTraceStep extends TraceStep {
  localId: string;
}
