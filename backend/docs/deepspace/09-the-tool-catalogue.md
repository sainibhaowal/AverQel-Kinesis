# 09. The tool catalogue

The native registry currently holds 156 entries: 155 actions and the
compatibility `discover_tools` broker. Each native action is declared once in the module
that owns its behaviour, and each tool returns a JSON result to the model.
This page groups the documented tools by subject, with the mode each
one runs under and the parameters it accepts. The runtime registry is the
authoritative inventory when a newer tool is added or a deployment narrows the
available set.

## Contents

- [Use case](#use-case)
- [Why it matters](#why-it-matters)
- [How it works](#how-it-works)
  - [The two modes](#the-two-modes)
  - [Files](#files)
  - [Shell and terminals](#shell-and-terminals)
  - [Remote runtime](#remote-runtime)
  - [Web](#web)
  - [Plans and goals](#plans-and-goals)
  - [Agents and teams](#agents-and-teams)
  - [Jobs and schedules](#jobs-and-schedules)
  - [Skills and workflows](#skills-and-workflows)
  - [Session log](#session-log)
  - [MCP](#mcp)
  - [Extensions and plugins](#extensions-and-plugins)
  - [Code and type graphs](#code-and-type-graphs)
  - [Programs, results, and inspection](#programs-results-and-inspection)
- [What to watch for](#what-to-watch-for)

## Use case

Read this page when you need to know what the agent can reach, or when you want
to write a hook, a plugin, or an extension that names a tool. Each provider
request receives the schemas allowed by its active deployment, preset, and
plan or task stage. The runtime registry and its status report are the source
of truth for the complete current set; this page is not an exhaustive
hand-maintained list of every registered name.

## Why it matters

- The mode of a tool decides how the runtime runs it. A `read` tool may run
  beside other read tools. A `write` tool runs under a write lock, one at a
  time.
- The parameters of a tool are checked before the tool runs. A call with an
  unknown parameter is refused, and so is a call that leaves out a required
  one.
- A deployment can withhold a tool. A tool that is switched off never appears
  in the schemas sent to the model and is still denied if a model guesses its
  name.

## How it works

Before the first model request, DeepSpace builds the provider-neutral schemas
for native tools that the current model, deployment, preset, extensions, and
active plan or task stage allow. The schemas are cached by their registry
digests and effective policy fingerprint, then copied into each provider
request. `discover_tools` is not used as a normal native-tool lookup step.
Every call is still validated and checked against current execution policy
before it runs. MCP stays separate: the model gets the small scoped broker,
which searches connected tool metadata only when a task needs it.

Tool-capable adapters must preserve the complete tool list they receive. The
Codex adapter has no local 128-tool truncation. A provider that does not support
function calling cannot execute native tools, and a deployment may withhold
tools whose settings or runtime prerequisites are unavailable.

Registration is not a claim that every action is runnable on every machine.
Settings, provider function-calling support, operating-system support, native
programs, credentials, and external services can narrow the tools offered for
a turn. The authenticated runtime-status API reports browser readiness and
computer-use readiness per operation. The desktop status must be checked on
the target OS; passing the source-level registry checks does not prove that a
native browser or desktop driver can launch there.

### The two modes

| Mode | What the runtime does |
|---|---|
| `read` | The call is safe, so it may run beside other read calls, up to `deepspace_max_concurrent_tools` at once. |
| `write` | The call changes something, so it runs under the write lock, one at a time. |

Every call also runs under a deadline. The deadline is the tool's own when it
declares one, and `deepspace_tool_timeout_seconds` otherwise. A call that
overruns fails with the code `TOOL_TIMEOUT`.

### Files

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `read` | read | Reads a workspace file or directory (immediate entries only), a Library file, the active note, durable memory, or a public web page/URL. | `limit`, `offset`, `path`, `target`, `url`, `query`, `file_id`, `filename`, `memory_key`, `folder_id`, `operation`, `max_characters`, `max_results`, `domains`, `time_range`, `provider`, `mode` |
| `write` | write | Creates, replaces, appends, renames, moves, or string-replaces a workspace file, Library file, the active note, or durable memory. Returns reviewable `diff` metadata. | `content`, `operation`, `path`, `target`, `file_id`, `filename`, `memory_key`, `folder_id`, `memory_scope`, `old_string`, `new_string`, `replace_all`, `expected_version`, `new_path`, `new_folder_name` |
| `fs_read` | read | Reads a workspace file or lists a directory with explicit filesystem arguments. | `path`, `offset`, `limit` |
| `fs_write` | write | Creates or replaces a workspace file with explicit filesystem semantics. | `path`, `content`, `mode` |
| `fs_edit` | write | Appends, replaces, renames, or moves a workspace file. | `path`, `operation`, `content`, `new_path`, `expected_version` |
| `fs_str_replace` | write | Replaces exact text in a workspace file. | `path`, `old_string`, `new_string`, `replace_all`, `expected_version` |
| `fs_delete` | write | Deletes a workspace file or directory. | `path`, `recursive` |
| `fs_glob` | read | Searches workspace paths by name pattern. | `pattern`, `path`, `entire_system`, `max_results` |
| `fs_grep` | read | Searches workspace file contents by regular expression. | `pattern`, `path`, `glob`, `output_mode`, `case_sensitive`, `max_results` |
| `fs_lock` | write | Acquires an exclusive lock on a workspace file. | `path`, `wait_ms` |
| `fs_unlock` | write | Releases a workspace file lock. | `path` |
| `fs_watch` | read | Registers a watch on a workspace path for change reporting. | `path` |
| `fs_unwatch` | write | Stops watching a workspace path. | `path` |
| `glob` | read | Lists workspace paths by name pattern. Without `**` lists the immediate directory only; `**` recurses. Replaces `fs_glob`. | `pattern`, `path`, `entire_system`, `max_results` |
| `grep` | read | Searches workspace file contents with a regular expression. Replaces `fs_grep`. | `pattern`, `path`, `entire_system`, `glob`, `output_mode`, `case_sensitive`, `max_results` |
| `lock` | write | Acquires an exclusive lock on a workspace file. Replaces `fs_lock`. | `path`, `wait_ms` |
| `unlock` | write | Releases a workspace file lock. Replaces `fs_unlock`. | `path` |
| `watch` | read | Registers a watch on a workspace path for change reporting. Replaces `fs_watch`. | `path` |
| `unwatch` | write | Stops watching a workspace path. Replaces `fs_unwatch`. | `path` |
| `delete` | write | Deletes a workspace file/directory, a Library file, or a durable memory. Replaces `fs_delete`. | `path`, `target`, `file_id`, `memory_key`, `recursive` |
| `stat` | read | Gets metadata for a workspace path. Replaces `fs_stat`. | `path` |
| `workspace_diff` | read | Shows what changed in the workspace, as a unified diff of the changed files together with their paths. | `max_bytes`, `path` |
| `read_image` | read | Reads a PNG, JPEG, WebP, or GIF image from the workspace and returns it to a vision-capable model. | `max_bytes`, `path` |
| `present` | write | Presents existing workspace-relative files as turn deliverables. Valid paths are kept if other paths are missing or invalid; refused paths are reported separately. | `paths` |

### Shell and terminals

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `bash` | write | Runs a shell command in the project workspace and returns its exit code and output. Use it for builds, tests, and version control. | `command`, `cwd`, `timeout_seconds` |
| `pwsh` | write | Runs a PowerShell command in the project workspace and returns its exit code and output. It is offered on Windows deployments. | `command`, `cwd`, `timeout_seconds` |
| `terminal_open` | write | Opens a persistent terminal session and returns its identifier. Pass a command to run at startup, or omit it for an interactive shell. | `command`, `cwd`, `shell` |
| `terminal_read` | read | Reads the output a terminal session has produced so far. The output is buffered and bounded, and a read returns the oldest pending bytes. | `max_bytes`, `session_id` |
| `terminal_write` | write | Sends input to a running terminal session, such as a command to run or an answer to a prompt. The result carries a `wait_reason`. | `background`, `data`, `session_id`, `wait_seconds` |
| `terminal_signal` | write | Sends a signal to the foreground process group of a running terminal session, such as `SIGINT` or `SIGTERM`. | `session_id`, `signal` |
| `terminal_close` | write | Closes a terminal session and stops the process it runs. | `session_id` |
| `terminal_list` | read | Lists the conversation's live terminal sessions. | none |
| `user_terminal_list` | read | Lists user-controlled UI terminal tabs beside the conversation. | none |
| `user_terminal_read` | read | Reads recent non-destructive output from a user-controlled UI terminal tab. | none |
| `terminal_job` | read | Reads the outcome of a background terminal write, such as the wait reason it settled with. | `job_id` |

### Remote runtime

These tools reach a remote host the deployment has reviewed. They are offered
only when `deepspace_ssh_runtime_enabled` is on.

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `ssh_host_list` | read | Lists the reviewed remote hosts this conversation may reach. | none |
| `ssh_run` | write | Runs a command on a reviewed remote host over SSH. The host key is checked and the command runs in the host's reviewed directory. | `command`, `host`, `stream`, `wait_seconds` |
| `ssh_fs_read` | read | Reads a text file on a reviewed remote host. A path that leaves the reviewed directory is refused. | `host`, `path` |
| `ssh_fs_write` | write | Writes a text file on a reviewed remote host. The file is written to a temporary name and renamed over the target, so a reader never sees half a file. | `content`, `host`, `path` |
| `ssh_fs_list` | read | Lists a directory on a reviewed remote host, with one entry per file carrying its name, its kind, and its size in bytes. | `host`, `path` |
| `ssh_fs_delete` | write | Removes a file from a reviewed remote host. | `host`, `path` |
| `ssh_terminal_open` | write | Opens a persistent terminal session on a reviewed remote host and returns its identifier. | `host` |
| `ssh_terminal_read` | read | Reads the output a remote terminal session has produced so far. | `max_bytes`, `session_id` |
| `ssh_terminal_write` | write | Sends input to a running remote terminal session. | `data`, `session_id` |
| `ssh_terminal_signal` | write | Sends a signal to a remote terminal session. `SIGINT`, `SIGQUIT`, and `SIGTSTP` reach the remote foreground process group. `SIGTERM`, `SIGHUP`, and `SIGKILL` end the connection and with it the session. | `session_id`, `signal` |
| `ssh_terminal_close` | write | Closes a remote terminal session and ends the connection it holds. | `session_id` |
| `ssh_stream_read` | read | Reads the output a streamed remote command has produced so far. The command keeps running. | `max_bytes`, `session_id`, `wait_seconds` |
| `ssh_stream_close` | write | Closes a streamed remote command and stops the command on the host. | `session_id` |

### Web

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `url_read` | read | Reads a public URL and returns extracted page text with retrieval status and a citation. | `url`, `allowed_domains` |
| `web_fetch` | read | Fetches a public HTTPS URL. It returns the page text for documents and the image metadata for pictures, so one tool covers both. | `allowed_domains`, `mode`, `url` |

### Plans and goals

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `plan_read` | read | Reads the conversation's current plan and its review state, including the user's feedback when they asked for changes. | none |
| `plan_submit` | write | Presents a finished plan for the user to review. The plan is Markdown that starts with a heading, names the steps in order, and states what each step will do and how it will be verified. The user approves it, asks for changes, or rejects it. | `plan`, `title` |
| `goal_read` | read | Reads the goals of the conversation. A goal is the standing objective of the conversation, and it survives a new turn. | `name` |
| `goal_set` | write | Creates, updates, or finishes a goal for the conversation. | `content`, `name`, `note`, `status` |

### Agents and teams

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `subagent` | write | Delegates a self-contained task to a child agent and receives its answer. The child works on its own context. Give it everything it needs in the task text. | `description`, `mode`, `model`, `persona`, `provider`, `task`, `tool_allow`, `tool_deny` |
| `subagent_fork` | write | Delegates a task to a child agent that inherits the conversation's recent history. The child answers once and ends. | `description`, `history_messages`, `model`, `persona`, `provider`, `task`, `tool_allow`, `tool_deny` |
| `send_message` | write | Sends a message to a continuable child agent by its id. The message is queued and the child runs it on its next turn. The call does not return the child's answer. | `agent_id`, `message` |
| `list_agents` | read | Lists a compact child-agent roster with stable ids, status, depth, and result availability. | `include_completed` |
| `get_agent` | read | Reads one child agent's detailed status and result by id; optional bounded wait for completion. | `agent_id`, `wait_timeout_seconds` |
| `list_subagent_models` | read | Lists the model routes a delegated child agent may run under, with the models each route offers. Use it to choose the provider and model you give a child. | none |
| `interrupt_agent` | write | Requests cancellation of a child agent by `agent_id` or a teammate by `target`. Only the current turn stops; queued messages stay queued. | `agent_id`, `target` |
| `wait_agent` | read | Waits until a teammate's state, a message, or a task on the shared board changes, and reads what changed. | `timeout_seconds` |
| `spawn_teammate` | write | Creates a named teammate that works the same task. The teammate is durable: it survives a restart and keeps the messages queued for it. | `model`, `name`, `persona`, `provider`, `tool_filter` |
| `team_send_message` | write | Sends a message to a named teammate. It reaches a running teammate at once and waits in the queue for one that is not running. | `body`, `to` |
| `list_teammates` | read | Compatibility detail view of named teammates and their last reported results. | none |
| `team_list_members` | read | Lists the compact canonical named-teammate roster and durable revision. | none |
| `team_get_member` | read | Reads one named teammate's detailed status and result by name. | `name` |
| `team_task_create` | write | Creates a task on the shared team board. Every teammate of the conversation works from the same board. | `body`, `depends_on`, `title` |
| `team_task_list` | read | Lists the tasks on the shared team board with their status, their owner, their dependencies, and their revision. | none |
| `team_task_update` | write | Updates a task on the shared team board. An update with an older revision is refused, so read the task again before you apply the change. | `body`, `owner`, `revision`, `status`, `task_id` |

### Jobs and schedules

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `job_list` | read | Lists the queued work of this conversation. | `limit`, `status` |
| `job_status` | read | Reads the status and the detail of one background job. | `job_id` |
| `job_output` | read | Reads the output a background job produced: the text it wrote and the results its tools returned. `wait_seconds` waits for a running job to finish. | `job_id`, `max_bytes`, `wait_seconds` |
| `job_kill` | write | Cancels one queued or running background job. | `job_id` |
| `schedule_create` | write | Creates a recurring follow-up for the conversation. The prompt is sent back into the conversation every `interval_minutes` minutes, so it has to stand on its own. | `interval_minutes`, `name`, `prompt` |
| `schedule_list` | read | Lists the recurring follow-ups of the conversation with their interval, their state, and the time they run next. | none |
| `schedule_update` | write | Changes a recurring follow-up: its name, its prompt, its interval, or whether it is active or paused. A paused schedule keeps its place but does not run. | `interval_minutes`, `name`, `prompt`, `schedule_id`, `status` |
| `schedule_delete` | write | Removes one recurring follow-up. The follow-up stops running and is no longer listed. | `schedule_id` |

### Skills and workflows

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `skill_list` | read | Lists the skills installed in the project workspace, filtered by the caller's skill scope. Returns `provider`, `rank`, `source`, `content_sha256`, and `invocation` policy per skill. | `query` |
| `skill_load` | read | Reads one skill's instructions. Read a skill before you follow it. Returns `provider`, `rank`, `source`, `content_sha256`, `invocation` policy, `resource_base`, and `instructions`. | `name` |
| `skill_resource` | read | Reads a linked file from a skill's resource directory. The path must stay within that skill. Binary resources are returned as base64. | `name`, `path` |
| `skill_validate` | read | Validates a draft skill document before it is installed. Checks frontmatter, name validity, missing descriptions, instruction length, duplicate names, and resource reachability. Returns `{ valid, issues }`. | `content`, `name` (optional) |
| `workflow_run` | write | Runs a named workspace workflow or an inline JavaScript workflow. The script drives children through `workflow.agent()`, `workflow.parallel()`, and `workflow.pipeline()`; a child call may declare a `schema` and then resolves to the validated JSON object. It supports `phase()`/`log()` progress and can return a durable background job handle. | `input`, `name`, `script`, `meta`, `run_in_background` |
| `ralph_run` | write | Runs a script from the project workspace over repeated fresh agents until one reports `RALPH_DONE` or the round budget is spent. | `max_rounds`, `script`, `task` |

### Session log

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `session_search` | read | Searches this account's past conversations for a text, such as a file name, a tool name, or a phrase from an earlier answer. It reports the conversations that mention the text, newest first, with the event that matched. | `limit`, `query` |
| `session_trace` | read | Reads the timeline of one conversation: its turns, its steps, and its tool calls in the order they happened. | `conversation_id` |
| `session_event_read` | read | Reads one event of one conversation in full, with the events before and after it. | `conversation_id`, `seq` |
| `session_event_search` | read | Searches the events of one conversation for a text. The events come back in the order the conversation recorded them. | `conversation_id`, `limit`, `query` |
| `session_event_trace` | read | Reads the lineage of one event: the turn it belongs to, the step it belongs to, and the events of that step. | `conversation_id`, `seq` |
| `session_reference` | read | Resolves explicit session mentions into a compact transcript snapshot. Every referenced session is scoped to the caller and limited to at most 50 turns. | `mentions`, `max_bytes`, `max_turns_per_session` |

`session_reference` accepts one or more `session:<conversation-id>` mentions;
an optional turn count in a mention can request fewer turns. The tool-level
`max_turns_per_session` is a hard cap, so a mention cannot request more turns
than the caller selected.

### MCP

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `list_mcp_resources` | read | Lists the resources the connected MCP servers publish, with the URI to read, the resource name, and the media type when the server publishes one. | none |
| `list_mcp_resource_templates` | read | Lists the resource URI templates the connected MCP servers publish. A template such as `file://{path}` describes a family of resource URIs. | none |
| `read_mcp_resource` | read | Reads one resource published by a connected MCP server. | `uri` |

### Extensions and plugins

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `extension_list` | read | Lists the extensions the conversation runs with. An extension adds guidance to the system prompt, registers an alias for a tool, or restricts which tools the agent may use. | none |
| `extension_write` | write | Installs or changes one extension. A restriction can only narrow what the agent may do; it cannot widen the deployment's own policy. | `aliases`, `approval_tools`, `deny_tools`, `description`, `guidance`, `name` |
| `extension_remove` | write | Removes one extension from the conversation. | `name` |
| `plugin_install` | write | Installs a plugin into the conversation's workspace, so the plugin's own tools become callable from the next turn. The deployment's policy always wins. | `description`, `enabled_by_default`, `guidance`, `handler`, `handler_kind`, `handler_module`, `handler_timeout_seconds`, `name`, `tools` |
| `plugin_manager` | write | Lists the plugins the deployment ships, and switches one on or off for this conversation. A plugin takes effect on the next turn. | `action`, `plugin_id` |

### Code and type graphs

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `type_graph` | read | Reads the type graph of the workspace: the classes, functions, methods, interfaces, and types it declares, and the references between them. Give a name to see where it is defined and what refers to it. | `name`, `path` |
| `code_metrics` | read | Counts the files and the lines of code in the workspace, grouped by file extension. | `path` |
| `load_workspace_dependencies` | read | Reports package versions and paths, package storage type, runtime platform, and available node, pnpm, python, LibreOffice, and Poppler binaries. In a frozen desktop app, Python package paths identify the executable archive and `python_package_storage` marks those entries as embedded. `office_runtime_sources` says whether Office tools come from the bundle or host PATH. Missing packages and binaries are omitted or null. | none |

### Programs, results, and inspection

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `run_code` | write | Runs one Python program that calls the tools as ordinary function calls. The program receives a `tool` function: `tool('web_search', {'query': '...'})` returns that tool's result. The program runs in a confined sandbox with no network, so every piece of data it needs must come from a tool call. | `code`, `timeout_seconds`, `tools` |
| `spill_read` | read | Reads a spilled tool result. A result too large for the context window is offloaded to durable storage and reported with a `spill_ref`. | `max_characters`, `offset`, `spill_ref` |
| `hook_run` | read | Asks the deployment's hooks about a tool call before the agent makes it. The hooks allow the call, block it with a reason, or ask about it. | `arguments`, `event`, `tool_name` |
| `averqel_inspect_list` | read | Lists the capabilities this runtime offers: the plugin system, the native tool registry, the sandbox backends, the provider routes, the terminal manager, and the schedule service. | none |
| `averqel_inspect_query` | read | Reads one capability of this runtime in detail, including the `files` reader inventory, conversion dependencies, limits, and current availability. | `capability` |
| `runtime_discover` | read | Reports what this runtime can do: the tools the agent may call, the plugins, the model routes a child may run under, and the installed extensions. The report runs nothing. | `kind` |

### Desktop OS

| Tool | Mode | What it does | Parameters |
|---|---|---|---|
| `desktop_screenshot` | read | Captures the active monitor under the user's cursor via AverQel Desktop (`<=1568px` PNG for vision + `512px` JPEG thumbnail) and checks Screen Recording permission on macOS. | none |
| `desktop_read_clipboard` | read | Reads current plain-text contents from the desktop clipboard via Electron. | none |
| `desktop_write_clipboard` | write | Writes plain text to the desktop clipboard via Electron. | `text` |
| `desktop_open_app` | write | Launches a local desktop application safely without shell invocation across macOS, Linux, and Windows. | `app` |
| `desktop_open_url` | write | Opens an `http://` or `https://` URL in the user's default desktop browser. | `url` |
| `desktop_list_windows` | read | Lists visible desktop applications and their open window titles across macOS, Linux, and Windows. | none |

## What to watch for

- The catalogue is not a promise that a tool is available. The deployment can
  switch one off, the conversation's preset can withhold it, and a connected
  service may be missing.
- A tool that fails reports a category and, where it has one, a stable code.
  The codes in use are `TOOL_TIMEOUT`, `FS_STALE_VERSION`, `FS_AMBIGUOUS_EDIT`,
  and `SANDBOX_UNAVAILABLE`.
- A tool that takes a path refuses a path that leaves the workspace. A refusal
  is a result the model can read and act on, not a crash.
- The `code_metrics` tool is a plugin tool, not a built-in one. It is listed
  here because the deployment ships it by default.
- The provider boundary may expose fewer names than the registry holds. It
  registers general-purpose tools such as `get_tool_result`, `web_search`,
  `web_fetch`, `image_read`, `read`, `write`, `glob`, `grep`, `lock`, `unlock`,
  `watch`, `unwatch`, `delete`, `stat`, `analyze`, `sandbox_execute`,
  `artifact_create`, `todo_write`, and `ask_user`. Schemas are sent directly
  after deployment and preset filtering; the model does not need a
  `discover_tools` round.
- This page describes the stable native groups in this release. A tool added
  later appears in the runtime's own report, which the agent can read through
  `runtime_discover` or `averqel_inspect_query`.
