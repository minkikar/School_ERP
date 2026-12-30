import { cx } from "../ui/basic";

/** An S hanging from a headline stroke, the way Devanagari letters do. */
export function Mark({ size = 28, className }: { size?: number; className?: string }) {
  return (
    <svg viewBox="0 0 32 32" width={size} height={size} aria-hidden className={cx("flex-none", className)}>
      <rect width="32" height="32" rx="6" fill="#1f4d3f" />
      <path d="M5 8.2h22" stroke="#fff" strokeWidth="2.9" strokeLinecap="square" />
      <path d="M16 8.2v3.1M21.2 14.6c-.7-2-2.7-3.3-5.2-3.3-3 0-5.3 1.6-5.3 4 0 5.2 10.9 2.6 10.9 8 0 2.4-2.5 4.1-5.6 4.1-2.9 0-5.1-1.3-5.8-3.5" fill="none" stroke="#fff" strokeWidth="2.9" />
    </svg>
  );
}

export function Wordmark({ size = 28, light }: { size?: number; light?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <Mark size={size} />
      <span className={cx("font-semibold tracking-[-0.01em]", light && "text-white")} style={{ fontSize: size * 0.76, lineHeight: 1 }}>
        Satrika
      </span>
    </span>
  );
}
