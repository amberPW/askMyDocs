import { useEffect, useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { queryKeys } from "../api/queryKeys";
import type { KnowledgeBase } from "../api/types";
import { Modal } from "./Modal";

type Notify = (message: string, tone?: "info" | "success" | "error") => void;

interface CreateKbDialogProps {
  open: boolean;
  onClose: () => void;
  onCreated: (knowledgeBase: KnowledgeBase) => void;
  notify: Notify;
}

export function CreateKbDialog({
  open,
  onClose,
  onCreated,
  notify,
}: CreateKbDialogProps) {
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setName("");
      setDescription("");
      setError(null);
      setBusy(false);
    }
  }, [open]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const trimmedName = name.trim();
    if (!trimmedName) {
      setError("请先填写知识库名称");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const created = await api.createKb({
        name: trimmedName,
        description: description.trim(),
      });
      await queryClient.invalidateQueries({ queryKey: queryKeys.kbs });
      onCreated(created);
      notify(`已创建知识库「${created.name}」`, "success");
      onClose();
    } catch (submitError) {
      setError(submitError instanceof Error ? submitError.message : "创建知识库失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!busy) {
          onClose();
        }
      }}
      title="新建知识库"
      eyebrow="KNOWLEDGE BASE"
      width="sm"
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>
            取消
          </button>
          <button
            type="submit"
            form="create-kb-form"
            className="btn btn-primary"
            disabled={busy}
          >
            {busy ? <span className="spinner spinner-light" /> : null}
            创建知识库
          </button>
        </>
      }
    >
      <form id="create-kb-form" className="form-stack" onSubmit={submit}>
        <div className="form-hint">
          按项目、产品线或主题拆分文档。每次检索只会在当前知识库内进行。
        </div>
        <label className="field">
          <span className="field-label">
            知识库名称 <i>必填</i>
          </span>
          <input
            className="text-input"
            value={name}
            onChange={(event) => setName(event.target.value)}
            maxLength={80}
            placeholder="例如：产品手册与客服 SOP"
            data-autofocus
          />
          <span className="field-counter">{name.length}/80</span>
        </label>
        <label className="field">
          <span className="field-label">一句话说明</span>
          <textarea
            className="text-input text-area"
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            maxLength={300}
            rows={3}
            placeholder="这个知识库收录什么内容，适合回答哪些问题？"
          />
          <span className="field-counter">{description.length}/300</span>
        </label>
        {error ? (
          <div className="form-error" role="alert">
            <AlertTriangle size={15} />
            {error}
          </div>
        ) : null}
      </form>
    </Modal>
  );
}

interface KbSettingsDialogProps {
  open: boolean;
  knowledgeBase: KnowledgeBase | null;
  canDelete: boolean;
  deleteHint: string;
  onClose: () => void;
  onDeleted: (knowledgeBaseId: string) => void;
  notify: Notify;
}

export function KbSettingsDialog({
  open,
  knowledgeBase,
  canDelete,
  deleteHint,
  onClose,
  onDeleted,
  notify,
}: KbSettingsDialogProps) {
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const kbId = knowledgeBase?.id ?? null;
  const kbName = knowledgeBase?.name ?? "";
  const kbDescription = knowledgeBase?.description ?? "";

  useEffect(() => {
    if (open && kbId) {
      setName(kbName);
      setDescription(kbDescription);
      setError(null);
      setBusy(false);
      setConfirmingDelete(false);
    }
  }, [open, kbId, kbName, kbDescription]);

  if (!knowledgeBase) {
    return null;
  }

  const formId = `edit-kb-${knowledgeBase.id}`;

  const save = async (event: FormEvent) => {
    event.preventDefault();
    const trimmedName = name.trim();
    if (!trimmedName) {
      setError("知识库名称不能为空");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const updated = await api.updateKb(knowledgeBase.id, {
        name: trimmedName,
        description: description.trim(),
      });
      await queryClient.invalidateQueries({ queryKey: queryKeys.kbs });
      notify(`已更新知识库「${updated.name}」`, "success");
      onClose();
    } catch (saveError) {
      setError(saveError instanceof Error ? saveError.message : "保存失败");
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.deleteKb(knowledgeBase.id);
      await queryClient.invalidateQueries({ queryKey: queryKeys.kbs });
      onDeleted(knowledgeBase.id);
      notify(`已删除知识库「${knowledgeBase.name}」`, "success");
      onClose();
    } catch (deleteError) {
      setError(deleteError instanceof Error ? deleteError.message : "删除知识库失败");
      setConfirmingDelete(false);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!busy) {
          onClose();
        }
      }}
      title="知识库设置"
      eyebrow="KNOWLEDGE BASE SETTINGS"
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>
            取消
          </button>
          <button type="submit" form={formId} className="btn btn-primary" disabled={busy}>
            {busy && !confirmingDelete ? <span className="spinner spinner-light" /> : null}
            保存修改
          </button>
        </>
      }
    >
      <form id={formId} className="form-stack" onSubmit={save}>
        <label className="field">
          <span className="field-label">知识库名称</span>
          <input
            className="text-input"
            value={name}
            onChange={(event) => setName(event.target.value)}
            maxLength={80}
            data-autofocus
          />
          <span className="field-counter">{name.length}/80</span>
        </label>
        <label className="field">
          <span className="field-label">一句话说明</span>
          <textarea
            className="text-input text-area"
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            maxLength={300}
            rows={3}
          />
          <span className="field-counter">{description.length}/300</span>
        </label>
        {error ? (
          <div className="form-error" role="alert">
            <AlertTriangle size={15} />
            {error}
          </div>
        ) : null}
      </form>

      <div className="danger-zone">
        <div className="danger-zone-copy">
          <strong>删除这个知识库</strong>
          <p>
            {canDelete
              ? "会同时删除其中的文档、切片、向量索引与全部对话记录，且无法恢复。"
              : deleteHint}
          </p>
        </div>
        {!confirmingDelete ? (
          <button
            type="button"
            className="btn btn-danger-outline"
            disabled={!canDelete || busy}
            onClick={() => setConfirmingDelete(true)}
          >
            <Trash2 size={15} />
            删除知识库
          </button>
        ) : null}
        {confirmingDelete ? (
          <div className="danger-confirm">
            <p>确定永久删除「{knowledgeBase.name}」吗？此操作不可撤销。</p>
            <div className="danger-confirm-actions">
              <button
                type="button"
                className="btn btn-ghost btn-small"
                onClick={() => setConfirmingDelete(false)}
                disabled={busy}
              >
                再想想
              </button>
              <button
                type="button"
                className="btn btn-danger btn-small"
                onClick={() => void remove()}
                disabled={busy}
              >
                {busy ? <span className="spinner spinner-light" /> : <Trash2 size={14} />}
                确认删除
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </Modal>
  );
}
