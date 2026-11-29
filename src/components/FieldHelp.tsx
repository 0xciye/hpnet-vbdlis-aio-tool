import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

interface FieldHelpProps {
  label?: string;
  tip: string;
}

export function FieldHelp({ label, tip }: FieldHelpProps) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number; width: number }>({ top: 0, left: 0, width: 296 });
  const btnRef = useRef<HTMLButtonElement | null>(null);
  const popRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const updatePosition = () => {
      const btn = btnRef.current;
      if (!btn) return;
      const rect = btn.getBoundingClientRect();
      const width = Math.min(310, Math.max(220, window.innerWidth - 24));
      let left = rect.left + rect.width / 2 - width / 2;
      if (left < 12) left = 12;
      if (left + width > window.innerWidth - 12) left = window.innerWidth - 12 - width;
      const spaceBelow = window.innerHeight - rect.bottom;
      const top = spaceBelow < 150 && rect.top > 150 ? rect.top - 120 : rect.bottom + 8;
      setPos({ top: Math.max(12, top), left, width });
    };
    updatePosition();
    const onDocDown = (e: MouseEvent) => {
      if (
        btnRef.current?.contains(e.target as Node) ||
        popRef.current?.contains(e.target as Node)
      ) {
        return;
      }
      setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    document.addEventListener("mousedown", onDocDown);
    document.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
      document.removeEventListener("mousedown", onDocDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <>
      <button
        ref={btnRef}
        type="button"
        title={tip}
        aria-label={label ? `Giải thích: ${label}` : "Giải thích trường dữ liệu"}
        aria-expanded={open}
        onClick={(e) => {
          e.preventDefault();
          e.stopPropagation();
          setOpen((v) => !v);
        }}
        className="ml-1 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-[var(--border-strong)] bg-[var(--bg-surface)] text-[10px] font-semibold leading-none text-[var(--text-muted)] transition-colors hover:border-[var(--accent)] hover:text-[var(--accent)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
      >
        ?
      </button>
      {open &&
        createPortal(
          <div
            ref={popRef}
            role="tooltip"
            style={{ top: pos.top, left: pos.left, width: pos.width }}
            className="fixed z-50 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-surface)] p-3 text-xs leading-relaxed text-[var(--text-primary)] shadow-lg"
          >
            {label && (
              <div className="mb-1 text-[11px] font-semibold text-[var(--accent)]">{label}</div>
            )}
            <p className="text-[var(--text-secondary)]">{tip}</p>
          </div>,
          document.body,
        )}
    </>
  );
}
