import { useEffect, useRef, useState } from "react";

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
  const opts = ensureOption(options, value);

  useEffect(() => {
    if (!open) return;
    const onClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, [open]);

  const summary = value
    ? formatOption
      ? formatOption(value)
      : value
    : loading
      ? "Loading…"
      : emptyLabel;

  return (
    <label className={className ? `field ${className}` : "field"}>
      <span className="field-label">{label}</span>
      <div className="check-dropdown" ref={containerRef}>
        <button
          type="button"
          className="select-input check-dropdown-trigger"
          disabled={disabled || loading || opts.length === 0}
          onClick={() => setOpen((o) => !o)}
        >
          <span className="check-dropdown-summary">{summary}</span>
        </button>
        {open ? (
          <div className="check-dropdown-panel">
            {opts.map((opt) => (
              <div
                key={opt}
                className={
                  opt === value
                    ? "check-dropdown-option check-dropdown-option-selected"
                    : "check-dropdown-option"
                }
                onClick={() => {
                  onChange(opt);
                  setOpen(false);
                }}
              >
                <span>{formatOption ? formatOption(opt) : opt}</span>
              </div>
            ))}
          </div>
        ) : null}
      </div>
      {hint ? <span className="hint">{hint}</span> : null}
    </label>
  );
}
