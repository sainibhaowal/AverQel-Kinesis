# Execution Loop & Scheduling (`services/context/execution`)

## Modules

- `turn_queue.py` — Durable turn queuing and regeneration control (1,476 LOC).
- `task_loop.py` — Iterative task-loop driver (1,183 LOC).
- `run_events.py` — Structured run/turn lifecycle events (550 LOC).
- `conversation_execution_limiter.py` — Per-conversation concurrency limiting (335 LOC).
- `execution_claims.py` — Execution claim acquisition/release (196 LOC).
- `execution_batches.py` — Parallel execution batch types (33 LOC).
