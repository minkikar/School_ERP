import { type ReactNode, createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Button, IconButton, type Tone, cx } from "./basic";
import { CheckCircle, WarningCircle, X } from "./icons";

type Toast = { id: number; text: string; tone: Tone };
type Ask = { title: string; body?: ReactNode; action: string; danger?: boolean };

const ToastContext = createContext<(text: string, tone?: Tone) => void>(() => {});
const ConfirmContext = createContext<(ask: Ask) => Promise<boolean>>(async () => false);

export const useToast = () => useContext(ToastContext);
/** Asks before something that is hard to undo. The button repeats the action, never just "OK". */
export const useConfirm = () => useContext(ConfirmContext);

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [ask, setAsk] = useState<(Ask & { answer: (yes: boolean) => void }) | null>(null);
  const next = useRef(1);

  const close = useCallback((id: number) => setToasts((all) => all.filter((t) => t.id !== id)), []);
  const toast = useCallback(
    (text: string, tone: Tone = "good") => {
      const id = next.current++;
      setToasts((all) => [...all.slice(-2), { id, text, tone }]);
      setTimeout(() => close(id), tone === "bad" ? 9000 : 4500);
    },
    [close],
  );
  const confirm = useCallback((question: Ask) => new Promise<boolean>((answer) => setAsk({ ...question, answer })), []);
  const settle = (yes: boolean) => {
    ask?.answer(yes);
    setAsk(null);
  };

  return (
    <ToastContext value={toast}>
      <ConfirmContext value={confirm}>
        {children}
        <Modal open={ask !== null} onClose={() => settle(false)} title={ask?.title ?? ""}>
          {ask?.body && <div className="px-5 pb-1 text-soft">{ask.body}</div>}
          <div className="flex justify-end gap-2 px-5 pt-4 pb-5">
            <Button onClick={() => settle(false)}>Go back</Button>
            <Button look={ask?.danger ? "danger" : "primary"} onClick={() => settle(true)} autoFocus>
              {ask?.action}
            </Button>
          </div>
        </Modal>
        <div aria-live="polite" className="pointer-events-none fixed inset-x-3 bottom-20 z-50 flex flex-col items-center gap-2 sm:bottom-6">
          {toasts.map(({ id, text, tone }) => (
            <div key={id} role={tone === "bad" ? "alert" : "status"} className="pointer-events-auto flex max-w-lg items-center gap-2.5 rounded-md bg-ink py-2 pr-1.5 pl-3.5 text-white shadow-float">
              {tone === "bad" ? <WarningCircle aria-hidden size={20} weight="fill" className="flex-none text-[#ff9d94]" /> : <CheckCircle aria-hidden size={20} weight="fill" className="flex-none text-[#8fd8b4]" />}
              <span>{text}</span>
              <button type="button" aria-label="Dismiss" onClick={() => close(id)} className="rounded-sm p-1.5 hover:bg-white/15">
                <X size={16} />
              </button>
            </div>
          ))}
        </div>
      </ConfirmContext>
    </ToastContext>
  );
}

type PanelProps = { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean };

/** The browser's own dialog traps focus, closes on Escape and returns focus to where it was. */
function useDialog(open: boolean) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return ref;
}

function Panel({ open, onClose, title, children, className, kind }: PanelProps & { className: string; kind: "drawer" | "modal" }) {
  const ref = useDialog(open);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      className={cx(kind, "flex-col bg-paper p-0 shadow-float open:flex", className)}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onMouseDown={(event) => event.target === event.currentTarget && onClose()}
    >
      {open && (
        <>
          <header className="flex flex-none items-center justify-between gap-3 px-5 pt-4 pb-3">
            <h2>{title}</h2>
            <IconButton label="Close" icon={<X size={18} />} onClick={onClose} />
          </header>
          <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
        </>
      )}
    </dialog>
  );
}

export const Drawer = (props: PanelProps) => <Panel {...props} kind="drawer" className={cx("mt-0 mr-0 mb-0 ml-auto h-dvh w-full", props.wide ? "sm:max-w-3xl" : "sm:max-w-lg")} />;
export const Modal = (props: PanelProps) => <Panel {...props} kind="modal" className={cx("m-auto max-h-[90dvh] w-[calc(100%-1.5rem)] rounded-lg", props.wide ? "max-w-3xl" : "max-w-md")} />;
