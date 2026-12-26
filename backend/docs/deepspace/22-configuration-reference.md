# 22. Configuration reference

This page covers the core `deepspace_*` settings used across the manual, with
their type, default, and effect. The complete settings model is declared in
`backend/app/core/config.py`; feature-specific settings are documented with
their owning chapters, including [telemetry](28-session-telemetry.md),
[invariants](29-runtime-invariants.md), [plugin HMR](30-plugin-hmr.md),
[permission presets](32-permission-presets.md), [conversation forks](35-conversation-fork.md),
[feedback](36-session-feedback.md), [headless runs](37-headless-profile.md),
[workflows](38-workflow-orchestration.md), and [goals](39-goal-driven-conversations.md).

## Use case

- An operator has to change one limit and needs to know its exact name,
  type, and default.
- A developer has to know which settings the runtime reads and which are
  only declared.
- Someone reviewing a deployment has to check the security settings first:
  the sandbox, the approval mode, the extension code switch, and the path
  root.

## Why it matters

- The defaults are a safe starting point, not a safe production setting.
  Workspace commands may use the network by default, while Read-only commands
  always have network access disabled. Destructive and high-risk actions still
  require approval when `deepspace_approval_mode` is `never`.
- A setting that does not exist is silently ignored. The settings class
  ignores an environment variable it does not declare, so a name that is
  read but not declared has no effect at all.
- A mistyped value is refused at load, not at use. A value outside the
  allowed range stops the process before a request is served.

## How it works

### How the settings are read

The settings class is `Settings` in `backend/app/core/config.py`. It is a
`pydantic-settings` model with:

- The environment prefix `AKS_`, so `deepspace_sandbox_backend` is set with
  `AKS_DEEPSPACE_SANDBOX_BACKEND`.
- The environment variable names case-insensitive.
- A `.env` file in the working directory.
- Extra environment variables ignored, so an unknown variable does not stop
  the process.

A value outside a setting's allowed range raises a validation error when
the settings are first read, so a bad value stops the start rather than
surfacing later.

### Sandbox and containment

| Setting                             | Type                                                           | Default                                                  | What it changes                                                                                                                                                                                                                          |
| ----------------------------------- | -------------------------------------------------------------- | -------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `deepspace_sandbox_backend`         | `auto`, `bwrap`, `landlock`, `sandbox-exec`, `windows`, `none` | `auto`                                                   | Which native operating-system cage runs shell commands and extension code. Read-only and Workspace shell sessions require a runner with full filesystem isolation and fail closed otherwise. Full access runs with local OS user rights. |
| `deepspace_sandbox_policy`          | `read-only`, `workspace-write`, `danger-full-access`           | Server: `workspace-write`; desktop: `danger-full-access` | Maximum permission mode a conversation may select. Presets and the user's selection may narrow it, never widen it.                                                                                                                       |
| `deepspace_sandbox_network`         | `bool`                                                         | `true`                                                   | Network policy for Workspace commands and plugin code. Read-only shell/terminal sessions always disable network access; Full access uses host networking.                                                                                |
| `deepspace_sandbox_required`        | `bool`                                                         | `true`                                                   | Compatibility status flag. Read-only and Workspace shell sessions always fail with `SANDBOX_UNAVAILABLE` if no runner enforces their boundary; setting this false does not allow an uncontained fallback.                                |
| `deepspace_sandbox_enabled`         | `bool`                                                         | `false`                                                  | Whether the optional, separately deployed code/data executor is used. It is not bundled with the local desktop app.                                                                                                                      |
| `deepspace_sandbox_url`             | `str` or `null`                                                | `null`                                                   | Optional URL for a separately deployed compatible executor. Empty means no isolated file/data execution service is configured.                                                                                                           |
| `deepspace_sandbox_token`           | `str` or `null`                                                | `null`                                                   | Optional bearer token for that separately deployed executor. Keep it out of source control.                                                                                                                                              |
| `deepspace_sandbox_timeout_seconds` | `int` (1-30)                                                   | `20`                                                     | The budget one call to that executor may take.                                                                                                                                                                                           |

### Shell

| Setting                            | Type                                                 | Default           | What it changes                                                                                                                                                                                     |
| ---------------------------------- | ---------------------------------------------------- | ----------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `deepspace_shell_enabled`          | `bool`                                               | `true`            | Whether the `bash` and `pwsh` tools are offered at all.                                                                                                                                             |
| `deepspace_permission_mode`        | `read-only`, `workspace-write`, `danger-full-access` | `workspace-write` | Permission mode new conversations start with. `deepspace_sandbox_policy` separately caps the maximum. The effective mode is the strictest of selection, preset restriction, and deployment maximum. |
| `deepspace_shell_timeout_seconds`  | `int` (1-900)                                        | `120`             | The budget one shell command may take.                                                                                                                                                              |
| `deepspace_shell_max_output_bytes` | `int` (1 024-20 000 000)                             | `1000000`         | The largest command output kept in the tool result.                                                                                                                                                 |
| `deepspace_shell_capture_bytes`    | `int` (65 536-64 000 000)                            | `8000000`         | The largest command output captured before it is spilled to durable storage and read back in pages.                                                                                                 |

### Terminal

| Setting                                            | Type                     | Default  | What it changes                                                                                                                                                                                                   |
| -------------------------------------------------- | ------------------------ | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `deepspace_terminal_enabled`                       | `bool`                   | `true`   | Whether persistent terminal tools and workspace terminal routes are available. When false, opening, listing, reading, writing, and streaming sessions are refused; the close route remains available for cleanup. |
| `deepspace_terminal_max_sessions_per_conversation` | `int` (1-32)             | `4`      | How many live terminal sessions one conversation may hold.                                                                                                                                                        |
| `deepspace_terminal_max_sessions`                  | `int` (1-256)            | `32`     | How many live terminal sessions the deployment may hold.                                                                                                                                                          |
| `deepspace_terminal_idle_timeout_seconds`          | `float` (30-86 400)      | `900.0`  | How long an unused session stays alive before it is closed.                                                                                                                                                       |
| `deepspace_terminal_max_output_bytes`              | `int` (1 024-20 000 000) | `262144` | The number of output bytes one session keeps. A session that writes more drops its oldest bytes.                                                                                                                  |

### Browser

| Setting                                  | Type                | Default | What it changes                                                                                                                                                        |
| ---------------------------------------- | ------------------- | ------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `deepspace_browser_enabled`              | `bool`              | `false` | Whether the deployment runs a browser runtime. The local single-machine deployment turns it on; every other deployment makes the choice itself.                        |
| `deepspace_browser_executable`           | `str`               | `""`    | The path of the Chromium binary the runtime starts. An empty value makes the runtime look for a browser in the usual places and report clearly when the host has none. |
| `deepspace_browser_idle_timeout_seconds` | `float` (30-86 400) | `900.0` | How long an unused browser session stays alive before it is closed.                                                                                                    |

### Tools and results

| Setting                                 | Type                                    | Default   | What it changes                                                                                                                                                                  |
| --------------------------------------- | --------------------------------------- | --------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `deepspace_max_concurrent_tools`        | `int` (1-32)                            | `8`       | How many tool calls one provider round may run at the same time. Independent read calls share the budget, and write calls stay serialised behind the write lock.                 |
| `deepspace_tool_timeout_seconds`        | `float` (greater than 0, at most 3 600) | `120.0`   | The wall-clock budget one tool call may take. A tool that declares its own deadline uses that one instead. An overrun fails with the code `TOOL_TIMEOUT`.                        |
| `deepspace_tool_result_prune_threshold` | `int` (1 024-200 000)                   | `8192`    | The character count above which a stored tool result is pruned from the request history and replaced by an excerpt plus a retrievable reference.                                 |
| `deepspace_spill_threshold_chars`       | `int` (2 000-500 000)                   | `24000`   | The character count above which a tool result is spilled to durable, content-addressed storage. The model receives a preview and a reference it can read back with `spill_read`. |
| `deepspace_spill_max_chars`             | `int` (10 000-20 000 000)               | `2000000` | The largest spilled result the spill store accepts, in characters.                                                                                                               |
| `deepspace_spill_backend`               | `storage`, `local`                      | `storage` | Selects tenant object storage or the private local spill store. Local mode is suitable for one machine; shared deployments should use storage.                                   |
| `deepspace_spill_local_root`            | `str`                                   | `""`      | Optional root for local spill files. An empty value uses the application's private storage root.                                                                                 |
| `deepspace_spill_retention_seconds`     | `int` (60-10 years)                     | `7776000` | How long expired spill objects are retained before cleanup.                                                                                                                      |
| `deepspace_runtime_manifest_path`       | `str`                                   | `""`      | Optional path to a platform-specific `runtime.json`; invalid configured manifests make dependency discovery unavailable rather than silently falling back to host paths.         |
| `deepspace_runtime_payload_source`      | `str`                                   | `""`      | Absolute path to bundled payload directory (carries `runtime.json` + `dependencies/`).                                                                                           |
| `deepspace_runtime_payload_root`        | `str`                                   | `""`      | Absolute path to installation directory under app home. When set, payload is copied here on first use with atomic rename and rollback.                                           |

The desktop PyInstaller onedir build embeds a platform-specific `runtime.json`
in its internal payload. The packaged backend's `--verify-runtime-manifest`
command checks the manifest, executable, platform, architecture, and bundled
Python modules before the artifact smoke test. Embedded Python packages point
to the executable archive that contains them; optional tools such as
LibreOffice and Poppler are reported only when the runtime actually includes
them. When the desktop uses its embedded manifest, Office commands may be
resolved from the host `PATH`; an explicitly configured manifest stays
restricted to its declared executables. The dependency report identifies the
source for each Office command. The Python script
`backend/scripts/runtime/generate_runtime_manifest.py` remains available for separately
assembled Python runtimes. `copy_runtime_payload()`
copies only manifest-declared packages and executables into a new destination,
records SHA-256 hashes, and verifies the copied payload. All declared paths
must resolve inside their runtime root.

### Agents and presets

| Setting                              | Type                               | Default        | What it changes                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| ------------------------------------ | ---------------------------------- | -------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `deepspace_default_preset`           | `str`                              | `standard`     | The agent preset a new conversation starts in. The catalogue holds `standard`, `ptc`, `minimal`, `creator`, and `custom`.                                                                                                                                                                                                                                                                                                                                                   |
| `deepspace_subagent_max_depth`       | `int` (0-8)                        | `3`            | How many nested delegations a root agent may start. Depth 3 lets a root delegate to a child that delegates once more.                                                                                                                                                                                                                                                                                                                                                       |
| `deepspace_subagent_max_rounds`      | `int` (0-500)                      | `64`           | Maximum tool/model rounds per delegated child or teammate turn. Setting `0` enables `ADAPTIVE_CHILD_MAX_ROUNDS` (`200`), with a penultimate wrap-up prompt and tool-free final synthesis round.                                                                                                                                                                                                                                                                             |
| `deepspace_subagent_max_children`    | `int` (1-64)                       | `16`           | How many children one conversation may hold at once. Every level obeys the same cap.                                                                                                                                                                                                                                                                                                                                                                                        |
| `deepspace_subagent_default_backend` | `str`                              | `"in-process"` | Default subagent backend when not specified in the tool call. Valid values: `in-process` (queued to background worker), `in-process-inline` (runs directly in the same call and returns answer immediately), `acp`, `claude-code`, `codex`, `dsh-sdk`, `kinesis-sdk`.                                                                                                                                                                                                       |
| `deepspace_agent_team_enabled`       | `bool`                             | `true`         | Whether named teammates are available.                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `deepspace_agent_team_max_members`   | `int` (2-32)                       | `8`            | How many named teammates one conversation may hold.                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `deepspace_plan_mode_enabled`        | `bool`                             | `true`         | Whether the plan mode and its plan submission tool are offered.                                                                                                                                                                                                                                                                                                                                                                                                             |
| `deepspace_approval_mode`            | `ask`, `never`                     | `never`        | `never` lets routine writes run without prompts; `ask` prompts for the listed ordinary write tools. Risk-based checks still require approval for broad/out-of-workspace deletes, `.git` or protected OS-setting changes, system administration, high-impact browser actions, page JavaScript, mutating SSH calls, and Full access plugin writes. Disk/root destruction and privilege escalation are blocked. Coordinate-only desktop clicks cannot be classified by target. |
| `deepspace_ptc_enabled`              | `bool`                             | `true`         | Whether programmatic tool calling is available at all.                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `deepspace_ptc_execution_mode`       | `oneshot`, `persistent`            | `oneshot`      | Whether each PTC request starts a fresh contained runtime or reuses the persistent session runtime.                                                                                                                                                                                                                                                                                                                                                                         |
| `deepspace_ptc_timeout_seconds`      | `int` (5-300)                      | `60`           | The budget one programmatic program may take.                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `deepspace_ptc_max_tool_calls`       | `int` (1-128)                      | `24`           | How many tool calls one program may make.                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `deepspace_reasoning_effort`         | `low`, `medium`, `high`, or `null` | `null`         | The reasoning effort a conversation asks for when its preset names none. A value the selected model does not support falls back to the provider's own default.                                                                                                                                                                                                                                                                                                              |
| `deepspace_default_reasoning_effort` | `low`, `medium`, `high`, or `null` | `null`         | The same setting under a second name. It is read when `deepspace_reasoning_effort` names none, so a deployment may use either name.                                                                                                                                                                                                                                                                                                                                         |

### Skills and Office processing

| Setting                                   | Type                 | Default | What it changes                                                                                                                             |
| ----------------------------------------- | -------------------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `deepspace_bundled_skills_enabled`        | `bool`               | `true`  | Includes enabled bundled skill definitions in the ranked skill registry.                                                                    |
| `deepspace_bundled_office_enabled`        | `bool`               | `true`  | Includes bundled Office skills and offers the `office_process` tool.                                                                        |
| `deepspace_bundled_badge_enabled`         | `bool`               | `true`  | Includes bundled quality-badge skills.                                                                                                      |
| `deepspace_skill_custom_roots`            | path-separated `str` | `""`    | Adds trusted skill roots, scanned after project skills and before user-shared skills. Each root may contain `name.md` or skill directories. |
| `deepspace_skill_user_invocation_enabled` | `bool`               | `true`  | Expands a direct `/skill-name request` or `@skill:name request` chat prompt using a skill marked `user-invocable: true`.                    |
| `deepspace_skill_remote_url`              | `str`                | `""`    | Optional HTTPS URL for a signed remote skill catalog bundle.                                                                                |
| `deepspace_skill_remote_public_key`       | `str`                | `""`    | Base64-encoded Ed25519 public key used to verify the remote catalog bundle.                                                                 |
| `deepspace_skill_enabled_names`           | `str`                | `""`    | Optional comma or semicolon separated skill allowlist; only these names are discoverable.                                                   |
| `deepspace_skill_disabled_names`          | `str`                | `""`    | Optional comma or semicolon separated skill denylist; these names are hidden.                                                               |
| `deepspace_skill_strict_names`            | `bool`               | `false` | Require portable kebab-case filesystem skill names; rejects underscores.                                                                    |
| `deepspace_skill_catalog_enabled`         | `bool`               | `true`  | Enables per-turn model-facing skill catalog injection.                                                                                      |
| `deepspace_skill_catalog_max_chars`       | `int` (0-200 000)    | `12000` | Character budget for the rendered catalog.                                                                                                  |
| `deepspace_skill_cache_ttl_seconds`       | `float` (0-60)       | `1.0`   | Registry cache TTL; `0.0` disables caching (tests default to `0.0`).                                                                        |
| `deepspace_skill_telemetry_enabled`       | `bool`               | `true`  | Emits structured skill events to session telemetry.                                                                                         |

Skill files are rescanned when the registry is read. The registry emits a
catalog-change event to registered listeners when that scan detects changed
content; it does not run a separate background filesystem watcher.
`office_process` uses the validated runtime manifest when configured and
otherwise resolves LibreOffice and `pdftoppm` from the active runtime or host.
It writes only under the current workspace, processes a private input copy,
and has bounded input size, page count, and execution time.

### The agent run

| Setting                               | Type                     | Default | What it changes                                                                                                                    |
| ------------------------------------- | ------------------------ | ------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `deepspace_agent_max_runtime_seconds` | `int` (0-86 400)         | `0`     | The wall-clock budget one agent turn may take (`0` = unlimited; runs until done or cancelled).                                     |
| `deepspace_agent_max_steps`           | `int \| None` (1-10 000) | `None`  | Optional per-turn step cap (`None` = unlimited). When reached, `tool_choice="none"` and `MAX_STEPS_PROMPT` request a text summary. |
| `deepspace_agent_retained_steps`      | `int` (100-10 000)       | `10000` | The number of agent steps one run keeps. The oldest steps are pruned from the run, so it is the size of the replayable history.    |

### Hooks

| Setting                         | Type   | Default | What it changes                                                                                                                    |
| ------------------------------- | ------ | ------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `deepspace_hook_manifest`       | `str`  | `""`    | The manifest that names the deployment's hooks. Empty, no hook runs.                                                               |
| `deepspace_hook_claude_dialect` | `bool` | `true`  | Whether the Claude Code and Codex answer format is accepted alongside DeepSpace's own answer, which is `allow`, `block`, or `ask`. |
| `deepspace_hook_audit_enabled`  | `bool` | `true`  | Whether every hook invocation writes the two events `hook/invoked` and `hook/result` to the typed log.                             |

### Plugins and extensions

| Setting                         | Type            | Default | What it changes                                                                                                                            |
| ------------------------------- | --------------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `deepspace_plugins_enabled`     | `bool`          | `true`  | Whether the plugin system is available to a conversation.                                                                                  |
| `deepspace_plugin_code_enabled` | `bool`          | `true`  | Whether an extension may run code. Off, extension code is refused entirely.                                                                |
| `deepspace_plugin_directory`    | `str`           | `""`    | The deployment's own plugin directory, read in addition to the built-in plugins.                                                           |
| `deepspace_extensions_dir`      | `str` or `null` | `null`  | The directory that holds the extensions the deployment installed for every conversation. Empty, `<local_storage_path>/extensions` is used. |

### MCP

| Setting                                      | Type                  | Default | What it changes                                      |
| -------------------------------------------- | --------------------- | ------- | ---------------------------------------------------- |
| `deepspace_mcp_max_search_results`           | `int` (1-20)          | `5`     | How many tools a catalogue search returns.           |
| `deepspace_mcp_max_schema_chars`             | `int` (1 000-20 000)  | `6000`  | The largest schema hint the broker returns.          |
| `deepspace_mcp_max_result_chars`             | `int` (2 000-100 000) | `12000` | The largest single tool result the broker returns.   |
| `deepspace_mcp_max_calls_per_turn`           | `int` (1-32)          | `8`     | How many MCP calls one turn may make.                |
| `deepspace_mcp_max_discovery_calls_per_turn` | `int` (1-32)          | `8`     | How many discovery calls one turn may make.          |
| `deepspace_mcp_max_result_chars_per_turn`    | `int` (4 000-500 000) | `60000` | The total MCP result size one turn may carry.        |
| `deepspace_mcp_max_argument_chars_per_call`  | `int` (1 000-100 000) | `20000` | The largest argument payload one MCP call may carry. |

### Workspaces

| Setting                    | Type            | Default | What it changes                                                                                                                                                                                                                                                                                                                                                    |
| -------------------------- | --------------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `deepspace_workspace_root` | `str` or `null` | `null`  | The base for workspaces. With no explicit root, standalone Kinesis uses `~/Kinesis` itself as the default project workspace; named-workspace registrations remain under `<AVERQEL_HOME>/workspaces`. Other local runtimes use `<AVERQEL_HOME>/workspaces/<tenant>/<user>`. Shared deployments and any explicit base keep `<base>/<tenant>/<user>` account scoping. |

### Browser and computer automation

| Setting                                     | Type                                                      | Default                                    | What it changes                                                                                                                                         |
| ------------------------------------------- | --------------------------------------------------------- | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `deepspace_browser_automation_enabled`      | `bool`                                                    | `true`                                     | Enables Playwright browser tools when the Python package and selected browser are available. Kinesis bundles Playwright; install a compatible browser on the device. |
| `deepspace_browser_automation_browser_type` | `chromium`, `firefox`, `webkit`                           | `chromium`                                 | The browser Playwright launches. Chromium uses the Playwright cache or detected Chromium, Chrome, Edge, or Brave; Firefox and WebKit must be installed separately. |
| `deepspace_browser_automation_headless`     | `bool`                                                    | `true`                                     | Whether the automation browser opens a visible window.                                                                                                  |
| `deepspace_computer_use_enabled`            | `bool`                                                    | `false` on server; `true` on Linux desktop | Enables local desktop actions when a display and driver dependencies are available.                                                                     |
| `deepspace_computer_use_provider`           | `local`, `vnc`, `cua`, `screenshot_vnc`, `screenshot_rdp` | `local` on Linux                           | `local` controls the X display with `xdotool` and a screenshot tool. The virtual `vnc` provider requires Xvfb and x11vnc; RDP is not implemented.       |
| `deepspace_desktop_tools_enabled`           | `bool`                                                    | `true`                                     | Enables Electron Desktop OS tools (`desktop_screenshot`, `desktop_read_clipboard`, `desktop_write_clipboard`, `desktop_open_app`, `desktop_open_url`, `desktop_list_windows`) when AverQel Desktop is connected. |

The runtime status endpoint reports `available` and a reason for each
automation feature. DeepSpace omits its browser or computer tool schemas when
the setting is disabled or required dependencies are missing. Linux `.deb`
and `.rpm` desktop packages install `xdotool` and `scrot`; AppImage users need
those programs on the host. The local computer driver requires an X11 display
or an XWayland display exposed as `DISPLAY`.

### Research and web reading

| Setting                              | Type                     | Default                  | What it changes                                                                                                                                                 |
| ------------------------------------ | ------------------------ | ------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `searxng_base_url`                   | `str`                    | `http://127.0.0.1:8888`  | The local SearXNG JSON endpoint used by the built-in web-search candidate.                                                                                      |
| `searxng_local_runtime_enabled`      | `bool`                   | `false`                  | Whether the local entrypoint supervises the native SearXNG process. `run_backend.py` enables it for desktop launches.                                           |
| `searxng_runtime_dir`                | `str` or `null`          | `null`                   | The directory for the local source checkout, virtual environment, settings, log, and PID marker. Empty, `~/.averqel-harness/searxng` is used.                   |
| `searxng_source_url`                 | `str`                    | official SearXNG Git URL | The source repository cloned for the local runtime.                                                                                                             |
| `searxng_source_ref`                 | `str`                    | `master`                 | The Git branch or tag cloned for the local runtime.                                                                                                             |
| `searxng_install_timeout_seconds`    | `int` (60-3600)          | `900`                    | The maximum time allowed for one native installation command.                                                                                                   |
| `searxng_start_timeout_seconds`      | `int` (10-300)           | `90`                     | The maximum time allowed for the local HTTP endpoint to become ready.                                                                                           |
| `deepspace_research_enabled`         | `bool`                   | `true`                   | Whether the web research path is available.                                                                                                                     |
| `deepspace_research_browser_enabled` | `bool`                   | `false`                  | Whether the isolated browser renderer is used to read a page that plain fetching cannot. It stays off until an isolated renderer is deployed and authenticated. |
| `deepspace_research_browser_url`     | `str` or `null`          | `null`                   | The address of that renderer.                                                                                                                                   |
| `deepspace_research_browser_token`   | `str` or `null`          | `null`                   | The bearer token that renderer expects.                                                                                                                         |
| `deepspace_url_read_timeout_seconds` | `int` (5-30)             | `15`                     | The budget one URL read may take.                                                                                                                               |
| `deepspace_url_read_max_bytes`       | `int` (16 384-2 000 000) | `2000000`                | The largest response one URL read may download.                                                                                                                 |
| `deepspace_url_read_max_chars`       | `int` (4 000-200 000)    | `48000`                  | The largest response one URL read may hand to the model. A large page cannot take the remaining context window in one tool result.                              |
| `deepspace_url_allowed_domains`      | `list[str]`              | `[]`                     | The domains a URL read may reach. Empty, any public host is allowed. A caller that names its own domains uses those instead.                                    |

### Models

| Setting                                     | Type             | Default | What it changes                                                                                                                                                            |
| ------------------------------------------- | ---------------- | ------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `deepspace_model_selection_mode`            | `auto`, `manual` | `auto`  | Whether the model is chosen for each turn or taken from the user's choice.                                                                                                 |
| `deepspace_model_auto_choice_enabled`       | `bool`           | `true`  | Whether the automatic choice is available at all. A conversation recorded as `auto` becomes `manual` when this is off.                                                     |
| `deepspace_provider_read_timeout_seconds`   | `int` (15-300)   | `300`   | The budget an idle provider stream may take. It never limits the model's output token budget.                                                                              |
| `deepspace_provider_prompt_caching_enabled` | `bool`           | `true`  | Whether provider-native, ephemeral prompt caching is used. Only paths an adapter implements explicitly are used, and no provider-specific field reaches a custom endpoint. |

### The rest

| Setting                                                  | Type                  | Default     | What it changes                                                                                                                                                                     |
| -------------------------------------------------------- | --------------------- | ----------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `deepspace_loop_guard_enabled`                           | `bool`                | `false`     | Whether the hard loop guard enforces per-turn call/repeat/time caps (off by default).                                                                                               |
| `deepspace_loop_guard_max_tool_calls`                    | `int` (1-1 000)       | `64`        | How many tool calls one turn may make.                                                                                                                                              |
| `deepspace_loop_guard_max_identical_calls`               | `int` (1-100)         | `4`         | How many times the same call with the same arguments may repeat.                                                                                                                    |
| `deepspace_loop_guard_max_repeated_arguments`            | `int` (1-200)         | `6`         | How many times the same arguments may repeat across different calls.                                                                                                                |
| `deepspace_loop_guard_max_turn_seconds`                  | `float` (30-7 200)    | `900.0`     | How long one turn may run.                                                                                                                                                          |
| `deepspace_repeat_tool_reminder_enabled`                 | `bool`                | `false`     | Whether the advisory nudge for an identical tool-call loop reaches the model (off by default).                                                                                      |
| `deepspace_repeat_tool_reminder_thresholds`              | `list[int]`           | `[3, 5, 8]` | Consecutive-call counts that produce the nudge. Every count is at least 2 and no count repeats.                                                                                     |
| `deepspace_repeat_tool_reminder_include`                 | `list[str]`           | `[]`        | Tool names the nudge tracks. An empty list tracks every tool.                                                                                                                       |
| `deepspace_repeat_tool_reminder_exclude`                 | `list[str]`           | `[]`        | Tool names the nudge never tracks. An excluded call neither advances nor resets a chain.                                                                                            |
| `deepspace_repeat_tool_reminder_arguments_preview_chars` | `int` (1-20 000)      | `500`       | Argument characters the detailed nudge shows.                                                                                                                                       |
| `deepspace_goal_driver_enabled`                          | `bool`                | `true`      | Whether the goal round driver may queue an automatic continuation round.                                                                                                            |
| `deepspace_goal_max_rounds_default`                      | `int` (1-500)         | `50`        | The round cap applied to a goal that does not name its own.                                                                                                                         |
| `deepspace_goal_reviewer_enabled`                        | `bool`                | `true`      | Enable the tool-free evidence reviewer (`judge_goal`) after each turn settles.                                                                                                      |
| `deepspace_goal_max_stalls`                              | `int` (1-10)          | `3`         | Consecutive no-tool rounds before an active goal is marked `blocked` (`stalled`).                                                                                                   |
| `deepspace_goal_blocked_threshold`                       | `int` (1-20)          | `3`         | The consecutive goal rounds the model needs before it may mark a goal blocked. A person may stop a goal at any time through `/goal`.                                                |
| `deepspace_compaction_keep_recent_messages`              | `int` (4-200)         | `24`        | How many recent messages the basic compaction stage always keeps. Older complete exchanges are replaced by one marker.                                                              |
| `deepspace_compaction_llm_enabled`                       | `bool`                | `true`      | Enable structured LLM checkpoint summarization during compaction.                                                                                                                   |
| `deepspace_compaction_background_precompute_enabled`     | `bool`                | `true`      | Schedule background checkpoint precomputation before the context ceiling is hit.                                                                                                    |
| `deepspace_compaction_precompute_lead_tokens`            | `int` (4 000-500 000) | `60000`     | Token lead distance before the context ceiling at which background precomputation starts.                                                                                           |
| `deepspace_compaction_llm_max_tokens`                    | `int` (500-10000)     | `4000`      | Maximum tokens for the LLM-generated summary.                                                                                                                                       |
| `deepspace_file_references_enabled`                      | `bool`                | `true`      | Enable file reference system prompt section and @file grammar parsing.                                                                                                              |
| `deepspace_workspace_changes_enabled`                    | `bool`                | `true`      | Enable git-based workspace changes recorder (per-turn diffs).                                                                                                                       |
| `deepspace_session_log_encryption`                       | `bool`                | `true`      | Encrypts session log payloads; if `true`, changed file paths are not visible in SQL.                                                                                                |
| `deepspace_ssh_runtime_enabled`                          | `bool`                | `true`      | Whether the remote runtime is available, so the whole tool surface can run on a reviewed remote host.                                                                               |
| `deepspace_ssh_key_directory`                            | `str`                 | `""`        | The directory that holds the private keys for the reviewed remote hosts. The database holds only the name of a key.                                                                 |
| `deepspace_acp_enabled`                                  | `bool`                | `false`     | Whether the Agent Client Protocol bridge is on, so a trusted programmatic client can drive a conversation over JSON-RPC.                                                            |
| `deepspace_proactive_daemon_enabled`                     | `bool`                | `false`     | Whether the proactive daemon runs. The daemon looks for the recurring schedules that are due and enqueues their runs, for a deployment that does not run the Celery beat scheduler. |
| `deepspace_proactive_daemon_interval_seconds`            | `int` (1-3 600)       | `60`        | How long the daemon waits between two passes over the schedules.                                                                                                                    |

### Host Web Server

| Setting                                            | Type            | Default     | What it changes                                                                          |
| -------------------------------------------------- | --------------- | ----------- | ---------------------------------------------------------------------------------------- |
| `deepspace_web_server_enabled`                     | `bool`          | `true`      | Whether the host HTTP server is started.                                                 |
| `deepspace_web_server_host`                        | `str`           | `127.0.0.1` | Bind host for the HTTP server. Loopback keeps it local; non-loopback serves the network. |
| `deepspace_web_server_port`                        | `int` (0-65535) | `3000`      | Bind port. `0` requests an OS-assigned port.                                             |
| `deepspace_web_server_tls_cert_file`               | `str` or `null` | `null`      | Path to TLS certificate file. When set with `tls_key_file`, serves HTTPS.                |
| `deepspace_web_server_tls_key_file`                | `str` or `null` | `null`      | Path to TLS private key file (unencrypted PEM).                                          |
| `deepspace_web_server_compression`                 | `bool`          | `false`     | Enable gzip compression on responses.                                                    |
| `deepspace_web_server_compression_threshold_bytes` | `int`           | `1024`      | Minimum response bytes to compress.                                                      |
| `deepspace_web_server_cors_origins`                | `list[str]`     | `["*"]`     | Allowed CORS origins.                                                                    |

### SPA Dist Server

| Setting                         | Type   | Default | What it changes                                      |
| ------------------------------- | ------ | ------- | ---------------------------------------------------- |
| `deepspace_spa_dist_enabled`    | `bool` | `true`  | Whether the SPA dist server is mounted.              |
| `deepspace_spa_dist_index`      | `str`  | `""`    | Absolute path to `index.html` of the built frontend. |
| `deepspace_spa_dist_index_path` | `str`  | `/`     | Path that serves the SPA index.                      |

### Directory Picker

| Setting                                  | Type                       | Default | What it changes                                                       |
| ---------------------------------------- | -------------------------- | ------- | --------------------------------------------------------------------- |
| `deepspace_directory_picker_mode`        | `auto`, `native`, `browse` | `auto`  | Which backend to use. `auto` chooses at boot based on host situation. |
| `deepspace_directory_picker_max_entries` | `int` (1-10000)            | `1000`  | Maximum entries per directory level in browse mode.                   |

### Open In App

| Setting                                  | Type                | Default | What it changes                                            |
| ---------------------------------------- | ------------------- | ------- | ---------------------------------------------------------- |
| `deepspace_open_in_app_enabled`          | `bool`              | `true`  | Whether the Open In App feature is available.              |
| `deepspace_open_in_app_probe_timeout_ms` | `int` (1000-120000) | `10000` | Per-command deadline for catalog resolution host commands. |
| `deepspace_open_in_app_icon_timeout_ms`  | `int` (1000-120000) | `10000` | Per-command deadline for icon extraction commands.         |
| `deepspace_open_in_app_launch_watch_ms`  | `int` (100-10000)   | `1000`  | Early-failure watch window per launch.                     |

### Plugin Inventory

| Setting                              | Type   | Default | What it changes                                  |
| ------------------------------------ | ------ | ------- | ------------------------------------------------ |
| `deepspace_plugin_inventory_enabled` | `bool` | `true`  | Whether the plugin inventory service is mounted. |

### Product Telemetry (OTEL)

| Setting                                       | Type           | Default                                              | What it changes                                   |
| --------------------------------------------- | -------------- | ---------------------------------------------------- | ------------------------------------------------- |
| `deepspace_telemetry_enabled`                 | `bool`         | `false`                                              | Whether the product telemetry service is started. |
| `deepspace_telemetry_endpoint`                | `str`          | `https://dsh-otel-collector.deepseeksvc.com/v1/logs` | OTLP/HTTP logs endpoint.                          |
| `deepspace_telemetry_service_name`            | `str`          | `deepspace`                                          | Service name on the OTel resource.                |
| `deepspace_telemetry_service_version`         | `str`          | `1.0.0`                                              | Service version on the OTel resource.             |
| `deepspace_telemetry_channel`                 | `str`          | `dsh_otel_report`                                    | Collector `x-channel` header.                     |
| `deepspace_telemetry_compression`             | `gzip`, `none` | `gzip`                                               | Compression for exported batches.                 |
| `deepspace_telemetry_max_export_batch_size`   | `int`          | `512`                                                | Maximum events per export batch.                  |
| `deepspace_telemetry_max_queue_size`          | `int`          | `2048`                                               | Maximum events queued before drop.                |
| `deepspace_telemetry_scheduled_delay_millis`  | `int`          | `30000`                                              | Partial-batch export interval (ms).               |
| `deepspace_telemetry_timeout_millis`          | `int`          | `15000`                                              | Exporter HTTP and retry deadline (ms).            |
| `deepspace_telemetry_export_timeout_millis`   | `int`          | `20000`                                              | Processor batch export deadline (ms).             |
| `deepspace_telemetry_shutdown_timeout_millis` | `int`          | `21000`                                              | Drain deadline on shutdown (ms).                  |

### Anonymous User Identity

| Setting                               | Type            | Default | What it changes                                  |
| ------------------------------------- | --------------- | ------- | ------------------------------------------------ |
| `deepspace_anonymous_user_id_enabled` | `bool`          | `true`  | Whether the anonymous user ID service is active. |
| `deepspace_anonymous_user_id_home`    | `str` or `null` | `null`  | Override for `$DSH_HOME`. Empty uses `~/.dsh`.   |

### Workflow runs

| Setting                                | Type                    | Default   | What it changes                                                                      |
| -------------------------------------- | ----------------------- | --------- | ------------------------------------------------------------------------------------ |
| `deepspace_workflow_runs_enabled`      | `bool`                  | `true`    | Enables the model-facing workflow tool and the workflow run surfaces.                |
| `deepspace_ptc_node_enabled`           | `bool`                  | `false`   | Enables the isolated Node.js PTC runtime required by inline JavaScript workflows.    |
| `deepspace_ptc_node_timeout_ms`        | `int` (5 000-600 000)   | `120 000` | Safety watchdog for one PTC process. It is not an additional workflow-wide deadline. |
| `deepspace_ptc_node_max_timeout_ms`    | `int` (5 000-3 600 000) | `600 000` | Deployment maximum for an explicitly requested PTC process budget.                   |
| `deepspace_ptc_node_max_pending_calls` | `int` (1-1 000)         | `128`     | Maximum framed host calls that may be pending in one PTC process.                    |

Workflow jobs also remain bounded by the workflow's own agent budget, the
native tool timeout, agent delegation limits, output/message limits, and the
caller's cancellation. `deepspace_ptc_max_tool_calls` bounds a `run_code`
program, which does not fan out on purpose; a workflow's own JavaScript
process may use up to `deepspace_ptc_node_max_timeout_ms`. There is no
separate fixed one-hour workflow deadline.

## What to watch for

- `AVERQEL_HOME` and `AVERQEL_AGENTS_HOME` are desktop path roots, not backend
  settings. Proxy configuration uses standard `HTTP_PROXY`, `HTTPS_PROXY`,
  `ALL_PROXY`, and `NO_PROXY` environment variables and is validated at
  startup; see [Application and shared agent paths](46-home-and-agent-paths.md),
  [Source-aware launch environment](47-launch-environment.md), and
  [Outbound HTTP proxy policy](48-outbound-http-proxy.md).
- Read-only and Workspace shell commands fail closed unless a full boundary
  is available. Landlock and the Windows runner do not fully isolate both
  filesystem and network access; install bubblewrap on Linux or use the macOS
  Seatbelt runner for those modes.
- A preset may narrow the user's selected mode, but it cannot widen the
  deployment maximum. `minimal` always runs read-only, and `ptc` always allows
  one level of delegation, whatever the deployment's numbers say.
- The web research path has no query, candidate, or fetch budget. The model
  drives the research itself with `web_search` and `web_fetch`, and the
  product does not run a second, hidden research pipeline, so there is
  nothing for such a limit to bound. The ceilings that do apply are
  `deepspace_url_read_max_bytes`, `deepspace_url_read_max_chars`, and the
  loop guard.
- `deepspace_terminal_enabled` is enforced by the chat tool catalogue,
  terminal dispatcher, and workspace terminal routes. The runtime status
  panel reports its value separately from `deepspace_shell_enabled`, which
  controls one-shot `bash` and `pwsh` tools.
- `deepspace_sandbox_policy` and `deepspace_permission_mode` carry the same
  three values but have different jobs: policy is the deployment maximum;
  permission mode is the start value. The runtime endpoint reports both.
- A value outside a setting's allowed range stops the process when the
  settings are first read. The message names the setting and the range.
- The `AKS_` prefix applies to every setting, including the ones this
  chapter lists. `AKS_DEEPSPACE_SPILL_THRESHOLD_CHARS=50000` sets
  `deepspace_spill_threshold_chars`.
