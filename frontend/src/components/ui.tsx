/** Small building blocks shared by every page. */
import { useState } from "react";
import type { ComponentProps, ReactNode } from "react";

import { ApiError } from "../api/client";
import styles from "./ui.module.css";

export const ui = styles;

interface PageProps {
  title: string;
  intro?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
}

export function Page({ title, intro, actions, children }: PageProps) {
  return (
    <div className={styles.page}>
      <header className={styles.pageHeader}>
        <div>
          <h1>{title}</h1>
          {intro && <p>{intro}</p>}
        </div>
        {actions && <div className={styles.actions}>{actions}</div>}
      </header>
      {children}
    </div>
  );
}

interface PanelProps {
  title: string;
  note?: ReactNode;
  children: ReactNode;
}

export function Panel({ title, note, children }: PanelProps) {
  return (
    <section className={styles.panel}>
      <div className={styles.panelHeader}>
        <h2>{title}</h2>
        {note && <span className={styles.panelNote}>{note}</span>}
      </div>
      {children}
    </section>
  );
}

type ButtonProps = ComponentProps<"button"> & { primary?: boolean };

export function Button({ primary = false, type = "button", ...props }: ButtonProps) {
  const className = primary ? `${styles.button} ${styles.primary}` : styles.button;
  return <button type={type} className={className} {...props} />;
}

export function Message({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className={styles.message}>
      <strong>{title}</strong>
      {children}
    </div>
  );
}

interface LoadingProps {
  what: string;
  height?: number;
}

/** Holds the space of what is coming. Appears after a moment, so fast loads never flash. */
export function Loading({ what, height = 240 }: LoadingProps) {
  return (
    <div role="status" className={styles.loading} style={{ minHeight: height }}>
      Loading {what}…
    </div>
  );
}

/** Says what just happened. The region stays mounted so screen readers announce it. */
export function Notice({ children }: { children?: ReactNode }) {
  return (
    <div role="status" className={children ? styles.notice : undefined}>
      {children}
    </div>
  );
}

interface ConfirmButtonProps {
  action: string;
  question: string;
  cancel: string;
  disabled?: boolean;
  onConfirm: () => void;
}

/** Asks in place before something that cannot be undone. */
export function ConfirmButton({
  action,
  question,
  cancel,
  disabled = false,
  onConfirm,
}: ConfirmButtonProps) {
  const [asking, setAsking] = useState(false);
  if (!asking) return <Button onClick={() => setAsking(true)}>{action}</Button>;
  return (
    <div
      role="group"
      aria-label={question}
      className={styles.confirm}
      onKeyDown={(event) => event.key === "Escape" && setAsking(false)}
    >
      <span>{question}</span>
      <Button autoFocus onClick={() => setAsking(false)}>
        {cancel}
      </Button>
      <Button primary disabled={disabled} onClick={onConfirm}>
        {action}
      </Button>
    </div>
  );
}

export function ErrorNote({ error }: { error: Error | null }) {
  if (error === null) return null;
  // The banner at the top already covers an API that cannot be reached.
  if (error instanceof ApiError && error.isUnreachable) return null;
  return (
    <p role="alert" className={styles.error}>
      {error.message}
    </p>
  );
}

export function Facts({ items }: { items: readonly (readonly [string, ReactNode])[] }) {
  return (
    <dl className={styles.facts}>
      {items.map(([term, value]) => (
        <div key={term}>
          <dt>{term}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

const TONES = {
  good: "var(--state-normal)",
  caution: "#8a5d00",
  bad: "var(--state-alarm)",
  neutral: "var(--state-idle)",
} as const;

const GLYPHS = {
  good: <path d="M2.5 6.5l2.5 2.5 5-6" fill="none" stroke="currentColor" strokeWidth="2" />,
  caution: <path d="M6 1l5.2 9.5H.8z" fill="currentColor" />,
  bad: <path d="M3.5.5h5l3 3v5l-3 3h-5l-3-3v-5z" fill="currentColor" />,
  neutral: <circle cx="6" cy="6" r="3.5" fill="none" stroke="currentColor" strokeWidth="2" />,
} as const;

/** Shape, colour and word together, so state never depends on colour alone. */
export function Tag({ tone, children }: { tone: keyof typeof TONES; children: ReactNode }) {
  return (
    <span className={styles.tag} style={{ color: TONES[tone] }}>
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
        {GLYPHS[tone]}
      </svg>
      {children}
    </span>
  );
}

interface FieldProps {
  label: string;
  hint?: string;
  children: ReactNode;
}

export function Field({ label, hint, children }: FieldProps) {
  return (
    <label className={styles.field}>
      <span>
        {label} {hint && <small>{hint}</small>}
      </span>
      {children}
    </label>
  );
}
