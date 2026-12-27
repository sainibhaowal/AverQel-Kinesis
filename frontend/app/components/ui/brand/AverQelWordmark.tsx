import { PRODUCT_NAME, PRODUCT_SHORT_NAME } from "@/lib/domain/brand";

type AverQelWordmarkProps = {
  size?: "hero" | "nav" | "footer" | "mobile";
  className?: string;
};

const WORDMARK_LETTERS = PRODUCT_SHORT_NAME.toUpperCase().split("");

/** Shared Kinesis wordmark with the animated RGB color wave. */
export default function AverQelWordmark({ size = "nav", className = "" }: AverQelWordmarkProps) {
  return (
    <span
      className={`averqel-wordmark averqel-wordmark--${size} ${className}`.trim()}
      role="img"
      aria-label={PRODUCT_NAME}
    >
      <span className="kinesis-rgb-wordmark" aria-hidden="true">
        {WORDMARK_LETTERS.map((letter, index) => (
          <span
            key={`${letter}-${index}`}
            className="kinesis-rgb-letter"
            style={{ animationDelay: `${(-index * 0.5).toFixed(1)}s` }}
          >
            {letter}
          </span>
        ))}
      </span>
    </span>
  );
}
