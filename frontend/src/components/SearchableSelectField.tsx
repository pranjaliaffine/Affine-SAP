import { useEffect, useId, useRef, useState } from "react";

function ensureOption(options: string[], current: string): string[] {
  const v = current.trim();
  if (!v || options.includes(v)) return options;
  return [v, ...options];
}

/** Closed-by-default single-select dropdown with a height-capped, scrollable
 * option panel — used instead of a native <select> whenever the option list
 * can be long, since a native <select>'s open listbox is rendered by the OS
 * and can't be capped/scrolled via CSS (it can cover the whole screen). */
export function SearchableSelectField({
  label,
  value,
  options,
  onChange,
  disabled,
  loading,
  emptyLabel,
  hint,
  formatOption,
  className,
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (v: string) => void;
  disabled?: boolean;
  loading?: boolean;
  emptyLabel: string;
  hint?: string;
  formatOption?: (opt: string) => string;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const listId = useId();
  const opts = ensureOption(options, value);
  const isDisabled = Boolean(disabled || loading || opts.length === 0);

  useEffect(() => {
    if (!open) return;

    const onPointerDown = (e: PointerEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };

    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  useEffect(() => {
    if (isDisabled) setOpen(false);
  }, [isDisabled]);

  const summary = value
    ? formatOption
      ? formatOption(value)
      : value
    : loading
      ? "Loading…"
      : emptyLabel;

  const selectOption = (opt: string) => {
    onChange(opt);
    setOpen(false);
  };

  return (
    <div className={className ? `field ${className}` : "field"}>
      <span className="field-label">{label}</span>
      <div
        className={open ? "check-dropdown check-dropdown-open" : "check-dropdown"}
        ref={containerRef}
      >
        <button
          type="button"
          className="select-input check-dropdown-trigger"
          disabled={isDisabled}
          aria-haspopup="listbox"
          aria-expanded={open}
          aria-controls={open ? listId : undefined}
          onClick={() => setOpen((o) => !o)}
        >
          <span className="check-dropdown-summary">{summary}</span>
        </button>
        {open ? (
          <div
            id={listId}
            className="check-dropdown-panel"
            role="listbox"
            aria-label={label}
          >
            {opts.map((opt) => {
              const selected = opt === value;
              return (
                <div
                  key={opt}
                  role="option"
                  aria-selected={selected}
                  className={
                    selected
                      ? "check-dropdown-option check-dropdown-option-selected"
                      : "check-dropdown-option"
                  }
                  onMouseDown={(e) => {
                    // Prevent the trigger from receiving a synthetic click via
                    // focus changes; selection closes the menu immediately.
                    e.preventDefault();
                    selectOption(opt);
                  }}
                >
                  <span>{formatOption ? formatOption(opt) : opt}</span>
                </div>
              );
            })}
          </div>
        ) : null}
      </div>
      {hint ? <span className="hint">{hint}</span> : null}
    </div>
  );
}
