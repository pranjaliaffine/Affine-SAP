import { useId, useState, type ReactNode } from "react";

interface AccordionProps {
  title: string;
  subtitle?: string;
  defaultOpen?: boolean;
  /** Controlled open state. When provided, the accordion no longer manages its own state. */
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  badge?: ReactNode;
  children: ReactNode;
}

export function Accordion({
  title,
  subtitle,
  defaultOpen = false,
  open,
  onOpenChange,
  badge,
  children,
}: AccordionProps) {
  const id = useId();
  const [internalOpen, setInternalOpen] = useState(defaultOpen);
  const isControlled = open !== undefined;
  const actualOpen = isControlled ? open : internalOpen;

  return (
    <details
      className="accordion"
      open={actualOpen}
      onToggle={(e) => {
        const next = (e.currentTarget as HTMLDetailsElement).open;
        if (!isControlled) setInternalOpen(next);
        onOpenChange?.(next);
      }}
    >
      <summary className="accordion-summary" aria-controls={id}>
        <span className="accordion-title-block">
          <span className="accordion-title">{title}</span>
          {subtitle ? <span className="accordion-subtitle">{subtitle}</span> : null}
        </span>
        {badge}
      </summary>
      <div className="accordion-body" id={id}>
        {children}
      </div>
    </details>
  );
}
