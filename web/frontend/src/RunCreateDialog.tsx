import { useEffect, useState } from "react";
import { createRun, previewInputMapping, startRun } from "./api";

interface RunCreateDialogProps {
  open: boolean;
  onClose: () => void;
  onCreated: (runId: string) => void;
}

export default function RunCreateDialog({ open, onClose, onCreated }: RunCreateDialogProps) {
  const [requirement, setRequirement] = useState(
    "一个 UART，115200 波特率，APB 接口，50MHz 时钟",
  );
  const [spec, setSpec] = useState("");
  const [rtl, setRtl] = useState("");
  const [skipS0, setSkipS0] = useState(false);
  const [skipS1, setSkipS1] = useState(false);
  const [skipS0Reason, setSkipS0Reason] = useState("");
  const [skipS1Reason, setSkipS1Reason] = useState("");
  const [preview, setPreview] = useState<Record<string, unknown> | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    const handle = window.setTimeout(() => {
      void previewInputMapping({
        requirement,
        spec,
        rtl,
        skip_s0: skipS0,
        skip_s1: skipS1,
        skip_s0_reason: skipS0Reason,
        skip_s1_reason: skipS1Reason,
      })
        .then((result) => {
          setPreview(result);
          setPreviewError(null);
        })
        .catch((caught) => {
          setPreview(null);
          setPreviewError(caught instanceof Error ? caught.message : String(caught));
        });
    }, 200);
    return () => window.clearTimeout(handle);
  }, [open, requirement, spec, rtl, skipS0, skipS1, skipS0Reason, skipS1Reason]);

  useEffect(() => {
    if (!open) return;
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [open, onClose]);

  if (!open) return null;

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const created = await createRun({
        requirement,
        spec,
        rtl,
        skip_s0: skipS0,
        skip_s1: skipS1,
        skip_s0_reason: skipS0Reason,
        skip_s1_reason: skipS1Reason,
      });
      await startRun(created.run_id);
      onCreated(created.run_id);
      onClose();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  };

  const pathPreview =
    preview && typeof preview.path_preview === "string"
      ? preview.path_preview
      : "等待输入后预览路径";
  const warnings = Array.isArray(preview?.warnings)
    ? (preview?.warnings as unknown[]).map(String)
    : [];

  return (
    <div className="palette-overlay" role="presentation" onClick={onClose}>
      <section
        className="create-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="create-run-heading"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="dialog-heading">
          <h2 id="create-run-heading">新建 Run</h2>
          <button type="button" onClick={onClose} aria-label="关闭新建 Run 对话框">
            关闭
          </button>
        </div>
        <p className="muted">
          Run 创建/启动走真实 orchestrator 事件链；自动 E2E 阶段执行使用显式标注的
          ui-fixture（非 LLM/非 EDA、非芯片签核证据）。
        </p>
        {error && <p className="panel-error" role="alert">{error}</p>}
        <div className="create-grid">
          <label htmlFor="create-requirement">
            需求原文（只读保存）
            <textarea
              id="create-requirement"
              value={requirement}
              onChange={(event) => setRequirement(event.target.value)}
              rows={3}
              autoFocus
            />
          </label>
          <label htmlFor="create-spec">
            已有规格（可选）
            <textarea
              id="create-spec"
              value={spec}
              onChange={(event) => setSpec(event.target.value)}
              rows={3}
            />
          </label>
          <label htmlFor="create-rtl">
            已有 RTL（可选）
            <textarea
              id="create-rtl"
              value={rtl}
              onChange={(event) => setRtl(event.target.value)}
              rows={3}
            />
          </label>
        </div>
        <div className="form-row">
          <label>
            <input
              type="checkbox"
              checked={skipS0}
              onChange={(event) => setSkipS0(event.target.checked)}
            />
            跳过 S0
          </label>
          {skipS0 && (
            <label className="form-wide" htmlFor="skip-s0-reason">
              S0 跳过原因
              <input
                id="skip-s0-reason"
                value={skipS0Reason}
                onChange={(event) => setSkipS0Reason(event.target.value)}
              />
            </label>
          )}
          <label>
            <input
              type="checkbox"
              checked={skipS1}
              onChange={(event) => setSkipS1(event.target.checked)}
            />
            跳过 S1
          </label>
          {skipS1 && (
            <label className="form-wide" htmlFor="skip-s1-reason">
              S1 跳过原因
              <input
                id="skip-s1-reason"
                value={skipS1Reason}
                onChange={(event) => setSkipS1Reason(event.target.value)}
              />
            </label>
          )}
        </div>
        <div className="input-mapping-preview" data-testid="input-mapping-preview">
          <strong>路径预览：</strong>
          <span>{pathPreview}</span>
          <div className="muted" data-testid="readonly-preview">
            数据只读保护：
            {preview?.user_source_readonly === true
              ? "是（用户原文只读，不覆盖原文）"
              : "否"}
          </div>
          {previewError && <span className="panel-error"> {previewError}</span>}
          {warnings.map((warning) => (
            <div key={warning} className="muted">
              {warning}
            </div>
          ))}
        </div>
        <div className="submit-row">
          <button type="button" onClick={() => void submit()} disabled={busy}>
            {busy ? "创建并启动中…" : "创建并启动 Run"}
          </button>
        </div>
      </section>
    </div>
  );
}
