# 74. Provider Health and Request Metrics

The provider-health disclosure summarizes recorded DeepSpace model requests for
the signed-in user. It is an account-scoped history, not a live check against a
provider.

## Use case

- Users can compare recent provider and model performance and failures.
- Support can use the current conversation ID to identify a conversation.
- Developers can confirm how the displayed samples and percentiles are formed.

## Why it matters

The summary must reflect committed request records consistently. Truncated
percentile selection, mixing failed and successful request samples, or a stale
snapshot after a realtime reconnect can make the display misleading.

## How it works

1. The chat service records one redacted metric row when a model request ends,
   including its provider, model, outcome, total elapsed milliseconds, and
   conversation ID. Prompt and response contents are not stored in the metric.
2. The summary endpoint reads the latest 1,000 rows for the authenticated
   tenant and user. Equal timestamps are ordered by metric ID to keep the
   sample boundary deterministic.
3. Failure rate is failed requests divided by all requests in the sample.
   Overall and per-provider latency percentiles use the same request sample,
   including failed requests whose elapsed time was recorded.
4. P50 and p95 use linear interpolation at position `(n - 1) * percentile` in
   the sorted latency values. Empty samples return no latency value; one-value
   samples return that value. The UI rounds interpolated milliseconds for
   display.
5. After a metric transaction commits, the server publishes a metric
   invalidation event. The client reloads the authorized summary in response.
   It also reloads after the realtime connection reconnects, so the REST
   snapshot catches up if an event was missed while disconnected. Responses
   from older overlapping refreshes are ignored.
6. The client suppresses both latency values for a sample if they are missing
   or inconsistent (for example, p95 is lower than p50). It does not display
   an impossible percentile comparison as valid data.

## What to watch for

- “Recent” means the newest 1,000 recorded requests, not a fixed number of
  hours or days. An old request can remain in the sample when usage is sparse.
- The widget updates after requests are recorded at completion or failure. It
  does not include an in-flight request whose metric has not been committed.
- If metric persistence or the summary API is unavailable, the UI keeps its
  last valid snapshot; realtime events are invalidations and do not carry
  metric values themselves.
- Percentiles describe the observed sample. Small samples have limited
  statistical meaning, especially for p95.
- The endpoint remains permission-checked and scoped to the authenticated
  tenant and user. Realtime notifications are sent only to that same principal.
- The all-zero UUID is an empty-conversation sentinel, not a support ID. The
  disclosure hides it and reports that no conversation is selected.
