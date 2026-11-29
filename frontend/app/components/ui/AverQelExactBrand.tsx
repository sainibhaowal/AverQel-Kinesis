import Image from "next/image";
import { PRODUCT_NAME, PRODUCT_SHORT_NAME } from "@/lib/brand";

const WORDMARK_LETTERS = PRODUCT_SHORT_NAME.toUpperCase().split("");

/** Shared AntiAtom lockup with the animated Kinesis wordmark. */
export default function AverQelExactBrand() {
  return (
    <span className="averqel-forge-login-lockup" role="img" aria-label={PRODUCT_NAME}>
      <Image
        src="/brand/AntiAtom_Icon.svg"
        alt=""
        width={144}
        height={144}
        priority
        sizes="144px"
        className="averqel-forge-login-lockup__icon"
      />
      <span className="averqel-forge-login-lockup__wordmark">
        <span
          className="kinesis-rgb-wordmark kinesis-rgb-wordmark--login"
          aria-hidden="true"
        >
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
    </span>
  );
}
