import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, streamMessage } from "../api/client";
import { queryKeys } from "../api/queryKeys";
import type {
  Citation,
  Conversation,
  LocalTraceStep,
  StreamEvent,
  StreamStage,
  ToolStartedData,
} from "../api/types";

export interface ActiveStream {
  kbId: string;
  conversationId: string | null;
  baseMessageIds: string[];
  question: string;
  content: string;
  citations: Citation[];
  trace: LocalTraceStep[];
  activeTool: ToolStartedData | null;
  runId: string | null;
  userMessageId: string | null;
  assistantMessageId: string | null;
  step: number;
  maxSteps: number;
  stage: StreamStage;
  startedAt: string;
}

export interface ChatErrorState {
  kbId: string;
  conversationId: string;
  message: string;
}

interface UseChatStreamOptions {
  kbId: string | null;
  conversationId: string | null;
  onConversationCreated: (conversation: Conversation) => void;
  notify: (message: string, tone?: "info" | "success" | "error") => void;
}

function mergeCitations(existing: Citation[], incoming: Citation[]): Citation[] {
  const byNumber = new Map<number, Citation>();
  for (const citation of [...existing, ...incoming]) {
    byNumber.set(citation.citation_no, citation);
  }
  return [...byNumber.values()].sort((a, b) => a.citation_no - b.citation_no);
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

function messageFromError(error: unknown): string {
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return "生成回答时出现未知错误，请稍后重试";
}

export function useChatStream({
  kbId,
  conversationId,
  onConversationCreated,
  notify,
}: UseChatStreamOptions) {
  const queryClient = useQueryClient();
  const [stream, setStream] = useState<ActiveStream | null>(null);
  const [chatError, setChatError] = useState<ChatErrorState | null>(null);
  const streamRef = useRef<ActiveStream | null>(null);
  const kbIdRef = useRef(kbId);
  const conversationIdRef = useRef(conversationId);
  const controllerRef = useRef<AbortController | null>(null);
  const stopTimerRef = useRef<number | null>(null);

  useEffect(() => {
    kbIdRef.current = kbId;
  }, [kbId]);

  useEffect(() => {
    conversationIdRef.current = conversationId;
  }, [conversationId]);

  const patchStream = useCallback(
    (patch: Partial<ActiveStream> | ((current: ActiveStream) => Partial<ActiveStream>)) => {
      const current = streamRef.current;
      if (!current) {
        return;
      }
      const next = { ...current, ...(typeof patch === "function" ? patch(current) : patch) };
      streamRef.current = next;
      setStream(next);
    },
    [],
  );

  const clearStream = useCallback(() => {
    streamRef.current = null;
    setStream(null);
  }, []);

  const clearStopTimer = useCallback(() => {
    if (stopTimerRef.current !== null) {
      window.clearTimeout(stopTimerRef.current);
      stopTimerRef.current = null;
    }
  }, []);

  const reconcile = useCallback(
    async (targetConversationId: string, targetKbId: string) => {
      clearStopTimer();
      await queryClient.invalidateQueries({
        queryKey: queryKeys.messages(targetConversationId),
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.conversations(targetKbId) }),
        queryClient.invalidateQueries({ queryKey: queryKeys.kbs }),
      ]);
      clearStream();
    },
    [clearStopTimer, clearStream, queryClient],
  );

  const dismissError = useCallback(() => setChatError(null), []);

  const start = useCallback(
    async (question: string, baseMessageIds: string[]) => {
      const activeKbId = kbIdRef.current;
      if (!activeKbId || streamRef.current) {
        return;
      }
      const trimmed = question.trim();
      if (!trimmed) {
        return;
      }

      setChatError(null);
      const controller = new AbortController();
      controllerRef.current = controller;
      const initial: ActiveStream = {
        kbId: activeKbId,
        conversationId: conversationIdRef.current,
        baseMessageIds: [...baseMessageIds],
        question: trimmed,
        content: "",
        citations: [],
        trace: [],
        activeTool: null,
        runId: null,
        userMessageId: null,
        assistantMessageId: null,
        step: 0,
        maxSteps: 0,
        stage: "connecting",
        startedAt: new Date().toISOString(),
      };
      streamRef.current = initial;
      setStream(initial);

      let targetConversationId = conversationIdRef.current;
      let terminal = false;
      let runError: string | null = null;

      const onEvent = (event: StreamEvent) => {
        switch (event.type) {
          case "run.started":
            patchStream({
              runId: event.data.run_id,
              userMessageId: event.data.user_message_id,
              assistantMessageId: event.data.assistant_message_id,
              stage: "thinking",
            });
            break;
          case "agent.step":
            patchStream({
              step: event.data.step,
              maxSteps: event.data.max_steps,
              stage: event.data.final ? "writing" : "thinking",
              activeTool: null,
            });
            break;
          case "tool.started":
            patchStream({
              step: event.data.step,
              stage: "searching",
              activeTool: event.data,
            });
            break;
          case "tool.completed":
            patchStream((current) => {
              const nextTrace: LocalTraceStep[] = [
                ...current.trace,
                { ...event.data.trace, localId: event.data.id },
              ];
              return {
                trace: nextTrace,
                citations: mergeCitations(current.citations, event.data.citations),
                stage: "thinking",
                activeTool: null,
              };
            });
            break;
          case "message.delta":
            patchStream((current) => ({
              content: current.content + event.data.delta,
              stage: "writing",
              activeTool: null,
            }));
            break;
          case "message.reset":
            patchStream({ content: "" });
            break;
          case "citations":
            patchStream({ citations: event.data.citations });
            break;
          case "run.completed":
            terminal = true;
            break;
          case "run.stopped":
            terminal = true;
            break;
          case "run.error":
            terminal = true;
            runError = event.data.message;
            break;
        }
      };

      try {
        if (!targetConversationId) {
          const conversation = await api.createConversation(activeKbId);
          targetConversationId = conversation.id;
          conversationIdRef.current = conversation.id;
          onConversationCreated(conversation);
          patchStream({ conversationId: conversation.id });
          void queryClient.invalidateQueries({
            queryKey: queryKeys.conversations(activeKbId),
          });
        }
        if (!targetConversationId) {
          throw new Error("无法创建对话");
        }
        if (controller.signal.aborted) {
          throw new DOMException("Aborted", "AbortError");
        }

        await streamMessage(targetConversationId, trimmed, controller.signal, onEvent);
        if (!terminal) {
          throw new Error("连接已中断，未收到完整的结束标记，请重试");
        }
        const resolvedConversationId = targetConversationId;

        if (runError) {
          try {
            await api.cancelRun(streamRef.current?.runId ?? "");
          } catch {
            // The run already ended; reconciliation below loads the failed turn.
          }
          await reconcile(resolvedConversationId, activeKbId);
          setChatError({
            kbId: activeKbId,
            conversationId: resolvedConversationId,
            message: runError,
          });
        } else {
          await reconcile(resolvedConversationId, activeKbId);
        }
      } catch (error) {
        clearStopTimer();
        const runId = streamRef.current?.runId ?? null;
        if (isAbortError(error)) {
          if (runId) {
            try {
              await api.cancelRun(runId);
            } catch {
              // Best effort: the route also handles client disconnects.
            }
          }
          await new Promise((resolve) => window.setTimeout(resolve, 300));
          if (targetConversationId) {
            await reconcile(targetConversationId, activeKbId).catch(() => clearStream());
          } else {
            clearStream();
          }
        } else {
          const message = messageFromError(error);
          if (runId) {
            try {
              await api.cancelRun(runId);
            } catch {
              // Ignore.
            }
          }
          if (targetConversationId) {
            await reconcile(targetConversationId, activeKbId).catch(() => clearStream());
            setChatError({
              kbId: activeKbId,
              conversationId: targetConversationId,
              message,
            });
          } else {
            clearStream();
            notify(message, "error");
          }
        }
      } finally {
        clearStopTimer();
        if (controllerRef.current === controller) {
          controllerRef.current = null;
        }
      }
    },
    [
      clearStopTimer,
      clearStream,
      notify,
      onConversationCreated,
      patchStream,
      queryClient,
      reconcile,
    ],
  );

  const stop = useCallback(async () => {
    const current = streamRef.current;
    if (!current || current.stage === "stopping") {
      return;
    }
    patchStream({ stage: "stopping", activeTool: null });
    if (!current.runId) {
      controllerRef.current?.abort();
      return;
    }
    try {
      await api.cancelRun(current.runId);
    } catch {
      // If the cancel request fails, the forced abort timeout below still stops reading.
    }
    clearStopTimer();
    stopTimerRef.current = window.setTimeout(() => {
      controllerRef.current?.abort();
    }, 5000);
  }, [clearStopTimer, patchStream]);

  return {
    stream,
    chatError,
    start,
    stop,
    dismissError,
    clearError: dismissError,
  };
}
