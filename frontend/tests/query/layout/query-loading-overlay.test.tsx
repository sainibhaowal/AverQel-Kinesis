import { render, screen } from "@testing-library/react";

import LoadingQuery from "@/app/dashboard/query/loading";

describe("Query loading overlay", () => {
  it("stacks the loading capsule above the dashboard header on desktop", () => {
    render(<LoadingQuery />);

    const loadingLabel = screen.getByText("Loading Query…");
    const loadingStatus = loadingLabel.closest('[role="status"]');

    expect(loadingStatus).not.toBeNull();
    expect(loadingStatus).toHaveClass("lg:z-30");
  });
});
