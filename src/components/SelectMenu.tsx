import { Check, ChevronDown, Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";

export interface SelectOption {
  value: string;
  label: string;
  description?: string;
  badge?: string;
  badgeTone?: "ok" | "muted" | "warn";
  group?: string;
  disabled?: boolean;
}

interface SelectMenuProps {
  value: string;
  onChange: (value: string) => void;
  options: SelectOption[];
  placeholder?: string;
  emptyText?: string;
  disabled?: boolean;
  searchable?: boolean;
  ariaLabel?: string;
  className?: string;
  triggerClassName?: string;
  minMenuWidth?: number;
  leadingIcon?: React.ReactNode;
  trailingBadge?: React.ReactNode;
}

export function SelectMenu({
  value,
  onChange,
  options,
  placeholder = "Chọn...",
  emptyText = "Không có mục nào",
  disabled = false,
  searchable,
  ariaLabel,
  className = "",
  triggerClassName = "",
  minMenuWidth,
  leadingIcon,
  trailingBadge,
}: SelectMenuProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const [pos, setPos] = useState<{ top: number; left: number; width: number; maxHeight: number } | null>(null);

  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const showSearch = searchable ?? options.length > 10;
  const selectedOption = useMemo(() => options.find((o) => o.value === value), [options, value]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return options;
    return options.filter(
      (o) =>
        o.label.toLowerCase().includes(q) ||
        o.value.toLowerCase().includes(q) ||
        (o.description && o.description.toLowerCase().includes(q)),
    );
  }, [options, query]);

  const updatePosition = () => {
    const el = triggerRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const menuWidth = Math.max(rect.width, minMenuWidth ?? 0);
    const spaceBelow = window.innerHeight - rect.bottom - 12;
    const spaceAbove = rect.top - 12;
    const openUp = spaceBelow < 220 && spaceAbove > spaceBelow;
    const maxHeight = Math.min(300, Math.max(140, openUp ? spaceAbove - 8 : spaceBelow - 8));
    const left = Math.max(8, Math.min(rect.left, window.innerWidth - menuWidth - 8));
    const top = openUp ? Math.max(8, rect.top - Math.min(maxHeight + (showSearch ? 44 : 12), spaceAbove)) : rect.bottom + 4;
    setPos({ top, left, width: menuWidth, maxHeight });
  };

  useEffect(() => {
    if (!open) return;
    updatePosition();
    const curIdx = filtered.findIndex((o) => o.value === value);
    setActiveIndex(curIdx >= 0 ? curIdx : 0);
    if (showSearch) {
      requestAnimationFrame(() => searchRef.current?.focus());
    }

    const onOutside = (e: MouseEvent) => {
      const target = e.target as Node;
      if (triggerRef.current?.contains(target) || menuRef.current?.contains(target)) return;
      setOpen(false);
      setQuery("");
    };
    const onResizeOrScroll = () => updatePosition();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        setQuery("");
        triggerRef.current?.focus();
      }
    };
    document.addEventListener("mousedown", onOutside);
    window.addEventListener("resize", onResizeOrScroll);
    window.addEventListener("scroll", onResizeOrScroll, true);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onOutside);
      window.removeEventListener("resize", onResizeOrScroll);
      window.removeEventListener("scroll", onResizeOrScroll, true);
      document.removeEventListener("keydown", onKey);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const handleSelect = (opt: SelectOption) => {
    if (opt.disabled) return;
    onChange(opt.value);
    setOpen(false);
    setQuery("");
    triggerRef.current?.focus();
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (disabled) return;
    if (!open) {
      if (e.key === "ArrowDown" || e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        setOpen(true);
      }
      return;
    }
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIndex((i) => (filtered.length ? (i + 1) % filtered.length : 0));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIndex((i) => (filtered.length ? (i - 1 + filtered.length) % filtered.length : 0));
    } else if (e.key === "Enter" && filtered[activeIndex]) {
      e.preventDefault();
      handleSelect(filtered[activeIndex]);
    }
  };

  // Group rendering preserving option order
  const renderedRows = useMemo(() => {
    const rows: Array<{ kind: "group"; title: string } | { kind: "option"; opt: SelectOption; index: number }> = [];
    let lastGroup: string | undefined;
    filtered.forEach((opt, idx) => {
      if (opt.group && opt.group !== lastGroup) {
        rows.push({ kind: "group", title: opt.group });
        lastGroup = opt.group;
      }
      rows.push({ kind: "option", opt, index: idx });
    });
    return rows;
  }, [filtered]);

  return (
    <div className={`relative ${className}`}>
      <button
        ref={triggerRef}
        type="button"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={ariaLabel}
        onClick={() => !disabled && setOpen((v) => !v)}
        onKeyDown={handleKeyDown}
        className={`field-input flex items-center justify-between gap-2 text-left cursor-pointer disabled:opacity-55 disabled:cursor-not-allowed ${triggerClassName}`}
        style={{
          borderColor: open ? "var(--accent)" : undefined,
        }}
      >
        <span className="flex items-center gap-2 min-w-0 flex-1">
          {leadingIcon}
          <span
            className="truncate"
            style={{ color: selectedOption ? "var(--text-primary)" : "var(--text-muted)" }}
          >
            {selectedOption ? selectedOption.label : placeholder}
          </span>
        </span>
        <span className="flex items-center gap-1.5 shrink-0">
          {trailingBadge}
          <ChevronDown
            className={`w-3.5 h-3.5 transition-transform duration-150 ${open ? "rotate-180" : ""}`}
            style={{ color: "var(--text-muted)" }}
          />
        </span>
      </button>

      {open &&
        pos &&
        createPortal(
          <div
            ref={menuRef}
            role="listbox"
            className="fixed z-50 rounded-lg border overflow-hidden"
            style={{
              top: pos.top,
              left: pos.left,
              width: pos.width,
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-strong)",
              boxShadow: "0 12px 28px rgba(0, 0, 0, 0.16)",
            }}
          >
            {showSearch && (
              <div className="p-2 border-b flex items-center gap-1.5" style={{ borderColor: "var(--border)" }}>
                <Search className="w-3.5 h-3.5 shrink-0" style={{ color: "var(--text-muted)" }} />
                <input
                  ref={searchRef}
                  value={query}
                  onChange={(e) => {
                    setQuery(e.target.value);
                    setActiveIndex(0);
                  }}
                  onKeyDown={handleKeyDown}
                  placeholder="Tìm nhanh..."
                  className="w-full bg-transparent text-xs focus:outline-none"
                  style={{ color: "var(--text-primary)" }}
                />
              </div>
            )}
            <div className="overflow-y-auto py-1" style={{ maxHeight: pos.maxHeight }}>
              {renderedRows.length === 0 ? (
                <div className="px-3 py-2.5 text-xs text-center" style={{ color: "var(--text-muted)" }}>
                  {emptyText}
                </div>
              ) : (
                renderedRows.map((row, rIdx) => {
                  if (row.kind === "group") {
                    return (
                      <div
                        key={`grp-${row.title}-${rIdx}`}
                        className="px-3 pt-2 pb-1 text-[10px] font-semibold uppercase tracking-wide"
                        style={{
                          color: "var(--text-muted)",
                          borderTop: rIdx > 0 ? "1px solid var(--border)" : undefined,
                          marginTop: rIdx > 0 ? "0.25rem" : undefined,
                        }}
                      >
                        {row.title}
                      </div>
                    );
                  }
                  const { opt, index } = row;
                  const isSelected = opt.value === value;
                  const isActive = index === activeIndex;
                  return (
                    <button
                      key={`${opt.value}-${index}`}
                      type="button"
                      role="option"
                      aria-selected={isSelected}
                      disabled={opt.disabled}
                      onMouseEnter={() => setActiveIndex(index)}
                      onClick={() => handleSelect(opt)}
                      className="w-full px-3 py-1.5 text-left text-xs flex items-center justify-between gap-2 transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
                      style={{
                        backgroundColor: isSelected
                          ? "var(--accent-soft)"
                          : isActive
                            ? "var(--bg-hover)"
                            : "transparent",
                        color: isSelected ? "var(--accent)" : "var(--text-primary)",
                      }}
                    >
                      <span className="min-w-0 flex-1">
                        <span className="block truncate font-medium">{opt.label}</span>
                        {opt.description && (
                          <span className="block truncate text-[11px]" style={{ color: "var(--text-muted)" }}>
                            {opt.description}
                          </span>
                        )}
                      </span>
                      <span className="flex items-center gap-1.5 shrink-0">
                        {opt.badge && (
                          <span
                            className="rounded px-1.5 py-0.5 text-[10px] font-medium"
                            style={{
                              backgroundColor:
                                opt.badgeTone === "ok"
                                  ? "var(--ok-soft)"
                                  : opt.badgeTone === "warn"
                                    ? "var(--warn-soft)"
                                    : "var(--bg-subtle)",
                              color:
                                opt.badgeTone === "ok"
                                  ? "var(--ok)"
                                  : opt.badgeTone === "warn"
                                    ? "var(--warn)"
                                    : "var(--text-muted)",
                            }}
                          >
                            {opt.badge}
                          </span>
                        )}
                        {isSelected && <Check className="w-3.5 h-3.5 shrink-0" />}
                      </span>
                    </button>
                  );
                })
              )}
            </div>
          </div>,
          document.body,
        )}
    </div>
  );
}
