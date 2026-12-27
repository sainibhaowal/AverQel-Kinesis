import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import AverQelWordmark from "@/app/components/ui/brand/AverQelWordmark";

it("renders AverQel with Kinesis on a second line", () => {
  render(<AverQelWordmark />);

  const wordmark = screen.getByLabelText("AverQel Kinesis");
  expect(wordmark).toHaveClass("averqel-wordmark", "averqel-wordmark--nav");
  expect(wordmark).toHaveAttribute("role", "img");
  expect(wordmark.querySelector(".kinesis-rgb-wordmark")).toHaveTextContent("KINESIS");
});

it("supports the compact mobile size", () => {
  render(<AverQelWordmark size="mobile" />);

  expect(screen.getByLabelText("AverQel Kinesis")).toHaveClass("averqel-wordmark--mobile");
});
