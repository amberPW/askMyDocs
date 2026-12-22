import { useEffect, useRef } from "react";
import { ArrowUp, FileQuestion, LockKeyhole, Square } from "lucide-react";

interface ComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onStop: () => void;
  onGoDocuments: () => void;
  busy: boolean;
  stopping: boolean;
  hasReadyDocs: boolean;
  maxChars: number;
  disabled?: boolean;
}

export function Composer({
  value,
  onChange,
  onSend,
  onStop,
  onGoDocuments,
  busy,
  stopping,
  hasReadyDocs,
  maxChars,
  disabled = false,
}: ComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const composingRef = useRef(false);

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) {
      return;
    }
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(textarea.scrollHeight, 176)}px`;
  }, [value]);

  const send = () => {
    if (!busy && !disabled && value.trim()) {
      onSend();
    }
  };

  return (
    <div className="composer-wrap">
      <div className={`composer ${busy ? "is-busy" : ""}`}>
        <textarea
          ref={textareaRef}
          className="composer-input"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={(event) => {
            if (
              event.key === "Enter" &&
              !event.shiftKey &&
              !event.nativeEvent.isComposing &&
              !composingRef.current
            ) {
              event.preventDefault();
              send();
            }
          }}
          onCompositionStart={() => {
            composingRef.current = true;
          }}
          onCompositionEnd={() => {
            composingRef.current = false;
          }}
          placeholder={
            busy
              ? "Agent 正在回答，稍等一下…"
              : "就当前知识库提问，例如：年假有几天？"
          }
          rows={1}
          maxLength={maxChars}
          disabled={disabled}
          aria-label="输入你的问题"
        />
        <div className="composer-actions">
          {value.length > maxChars * 0.8 ? (
            <span className="composer-count">
              {value.length}/{maxChars}
            </span>
          ) : null}
          {busy ? (
            <button
              type="button"
              className="send-btn stop-btn"
              onClick={onStop}
              disabled={stopping}
              aria-label="停止生成"
              title="停止生成并保留已生成的内容"
            >
              {stopping ? <span className="spinner spinner-light" /> : <Square size={14} fill="currentColor" />}
            </button>
          ) : (
            <button
              type="button"
              className="send-btn"
              onClick={send}
              disabled={disabled || !value.trim()}
              aria-label="发送问题"
              title="发送（Enter）"
            >
              <ArrowUp size={19} strokeWidth={2.4} />
            </button>
          )}
        </div>
      </div>
      <div className="composer-foot">
        <span className="composer-keys">
          <kbd>Enter</kbd> 发送
          <span className="dot-sep">·</span>
          <kbd>Shift</kbd> + <kbd>Enter</kbd> 换行
        </span>
        {!hasReadyDocs && !busy ? (
          <button type="button" className="composer-warning" onClick={onGoDocuments}>
            <FileQuestion size={13} />
            当前没有可用文档，先上传文档
          </button>
        ) : (
          <span className="composer-safe">
            <LockKeyhole size={12} />
            回答只依据检索到的片段
          </span>
        )}
      </div>
    </div>
  );
}
