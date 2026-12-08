import Link from "next/link";
import { DocsCards, DocsSection, DocsShell } from "../_components/DocsShell";

export default function DeepSpaceDocsPage() {
  return (
    <DocsShell
      title="DeepSpace workspace"
      intro="DeepSpace is AverQel’s conversation-led workspace for research, writing, analysis, and continuing work. It brings the conversation and DeepSpace-owned working files together, while using optional providers and tools only when the deployment and user permissions allow them."
    >
      <DocsCards
        items={[
          {
            title: "Conversations",
            body: "Open and continue saved conversations. Responses may stream, and work that uses background execution can show queued or running state.",
          },
          {
            title: "Research & tools",
            body: "Configured web research, approved MCP tools, and other enabled capabilities can extend a conversation. Provider choice, policy, approvals, and service availability determine which actions can run.",
          },
          {
            title: "Working Library & notes",
            body: "DeepSpace has a Library and editor for files and deliverables associated with DeepSpace work. This is distinct from the source-file Documents Hub.",
          },
          {
            title: "Optional capabilities",
            body: "Image and video generation, sandbox execution, schedules, and some integrations require configured providers or additional services. Available models depend on your provider account and permissions; see each guide for setup and limits.",
          },
        ]}
      />
      <DocsSection title="Choose the right area">
        <ul className="list-disc space-y-2 pl-6">
          <li>
            <strong>Documents Hub:</strong> upload, inspect, organize, and manage source documents.
          </li>
          <li>
            <strong>Query:</strong> ask focused questions over accessible source documents and
            inspect cited evidence.
          </li>
          <li>
            <strong>DeepSpace:</strong> conduct broader conversational work and use supported tools,
            notes, or DeepSpace Library files when available.
          </li>
          <li>
            <strong>Qel Connect:</strong> collaborate with invited members around explicitly shared
            content.
          </li>
        </ul>
      </DocsSection>
      <DocsSection title="How DeepSpace works">
        <p>
          A DeepSpace turn is a loop, not a single request. The model is asked for a reply; if the
          reply asks for tools, the product runs them and sends the results back; the model is asked
          again. The turn ends when the model answers in words. The loop is guarded, so a model that
          keeps repeating itself is stopped instead of spending the budget.
        </p>
        <p>
          Every step is written to a typed log, so the whole trajectory - what the model asked, what
          the tools returned, and what was decided - can be read back later. The agent can also read
          that log itself, which is how it recalls what it already did in an earlier conversation
          instead of starting over.
        </p>
        <p>
          The tools are not a fixed list the model has to guess from. The model sees a compact
          catalogue and loads the exact instructions for a tool when it decides to use it, so a
          deployment with many tools stays efficient. The native tools cover files, the shell,
          terminals, remote hosts, search, planning, goals, agents and teams, jobs and schedules,
          skills, workflows, image and video generation, the session log, connected MCP servers,
          extensions and plugins, code and type graphs, and the web.
        </p>
      </DocsSection>
      <DocsSection title="Workspace panel">
        <p>
          The workspace panel opens on the surface you selected, or on Start when opened from the
          panel control. It begins with one tab; use the plus button to open Files, Terminal,
          Browser, Jobs, Workflows, Trajectory, or Deliverables. Tabs stay available while you move
          between them, and closing the last tab returns to Start.
        </p>
        <p>
          Closing the last tab in one side of a split collapses the panel to one pane and keeps the
          remaining tabs visible. Closing every tab returns to Start.
        </p>
        <p>
          Selecting a workspace file — either from the Files tree or from the compact attachment
          wrap chips shown above an assistant message&apos;s footer for files produced during that
          turn — opens a separate tab with the same format-aware preview surface used by the
          Library. HTML files render in a sandboxed preview frame alongside their source; Markdown,
          CSV, documents, images, SVG, PDFs, media, and ZIP entries preview in place; large or
          opaque binaries show direct download and host-application actions; and source files retain
          a syntax-highlighted review and diff view. Markdown opens in rendered Preview mode, with
          the File tab available for its source text. The panel can be resized, split, or viewed
          fullscreen. Opening the workspace in another application uses only the host applications
          returned by DeepSpace&apos;s verified launcher catalog.
        </p>
        <p>
          The Files tree keeps Copy, Paste, Rename, and Delete controls visible on every file and
          folder. Copy selects an entry; Paste in the header puts it in the workspace root, while a
          row&apos;s Paste control puts it inside that folder or beside that file. Copies receive an
          available name and never replace existing entries. Rename stays in the same folder, and
          Delete asks for confirmation before removing a file or the folder&apos;s contents. These
          actions follow the conversation&apos;s workspace write permissions.
        </p>
      </DocsSection>
      <DocsSection title="Agents that work in parallel">
        <p>
          A long task does not have to run in one turn. The agent can start a child agent, hand it a
          piece of the work, and keep going itself. A child is a full agent with its own
          conversation, its own model, its own tools, and its own history; it runs in a worker, so
          the parent&apos;s turn is not blocked while it works. Up to sixteen children may run under
          one parent, and the depth of the tree is bounded by the deployment.
        </p>
        <p>
          A child can be one-shot, which runs once and finishes, or continuable, which can receive
          more messages later. The message goes into the child&apos;s own queue, so a message that
          arrives while the child is busy is answered by its next turn rather than lost.
        </p>
        <p>
          Named teammates are continuable children with a name, so the agent can address one the way
          it addresses a person: &ldquo;Ada, take the billing questions.&rdquo; The teammates of a
          conversation share a task board. An update names the revision it expects, so two teammates
          cannot quietly overwrite each other&apos;s work, and the agent can read what each teammate
          last reported.
        </p>
        <p>
          Read calls run together - the deployment allows eight at a time - while write calls run
          one at a time, because two writes at once would fight over the same files. A call that
          takes too long is stopped at its deadline, and a result too large to send to the model is
          spilled to storage and replaced with a small reference the model can read back.
        </p>
      </DocsSection>
      <DocsSection title="Workflows">
        <p>
          A <strong>workflow</strong> is a way to ask for one piece of work to be split across
          several agents at once. A normal chat turn is one agent answering one question; a workflow
          is the agent deciding how many workers the job needs, what each one checks, and how the
          answers are combined. An audit over fifty files, a migration with many files to change, or
          a set of findings that should be checked from several angles are the jobs a workflow is
          for. One or two extra opinions are not: the agent delegates those directly.
        </p>
        <p>
          The agent writes the workflow itself. It can run one child at a time, several at once, or
          every item of a list through the same steps, and it can ask a child for one JSON object
          instead of prose, so the answers can be checked and counted without reading them by eye.
          The <strong>Workflows</strong> button above the transcript shows every run of the
          conversation: the phase it is in, the log lines it writes, how many agents it started, and
          the result it produced. The progress appears while the run is in flight, and the same list
          is still there after the conversation is closed.
        </p>
        <p>
          A workflow that should run the same way again can be kept as a named document. The
          <strong>Workflow Editor</strong> button opens them: a document lists the steps and which
          step depends on which, each step runs as its own agent, and the document lives in the
          conversation&apos;s own workspace. After it is saved, the agent can run it by name.
        </p>
      </DocsSection>
      <DocsSection title="Work that continues in the background">
        <p>
          Three kinds of work outlive the turn. A <strong>job</strong> is a long tool call the
          product runs in the background; the agent can list the jobs, read their output, and stop
          one. A <strong>schedule</strong> is work the product runs later on a timetable, and the
          agent can create, change, and remove them. A <strong>terminal job</strong> runs a command
          in a terminal session in the background and hands back a handle to collect the result.
        </p>
        <p>
          A second prompt typed while a turn runs is queued rather than dropped. The composer shows
          the queue, and the user can edit, steer, or remove a queued prompt. A prompt that failed
          is never left in the visible queue; its error stays in the conversation and does not block
          later queued work.
        </p>
      </DocsSection>
      <DocsSection title="Guards a deployment can add">
        <p>
          A hook is a small program the deployment runs around a tool call. It can let the call
          through, block it with a reason the model then reads, or ask about it. A hook that asks
          does not refuse the call: the call waits, the user sees the question with the hook&apos;s
          reason, and the call runs if the user approves. The hooks are not asked about the same
          call a second time, so an approval never turns into a loop of approvals.
        </p>
        <p>
          Hooks may be written in DeepSpace&apos;s own shape or in the Claude Code and Codex shape,
          and a hook that exits with status 2 and writes its reason on standard error blocks the
          call. Every invocation is written to the typed log, so a block can be read back
          afterwards. A hook that is broken, slow, or missing never blocks the agent: it is treated
          as allowing the call.
        </p>
      </DocsSection>
      <DocsSection title="Following the work">
        <p>
          Every turn leaves a trail: the messages, the model requests, each tool call and its
          result, each step, the mode changes, and the hook invocations. The conversation you read
          in the app is a view of that trail, which is why a conversation that was interrupted, or
          that ran in the background, can still be followed afterwards.
        </p>
        <p>
          When a conversation grows past what the model can hold, the older part is summarised and
          the recent messages are kept, so the work continues with the context that matters and
          without the transcript growing without limit.
        </p>
      </DocsSection>
      <DocsSection title="Safety, privacy, and the local mode">
        <p>
          Every conversation, file, terminal session, workspace, and tool call belongs to one tenant
          and one user. Another account&apos;s identifier is refused exactly like one that does not
          exist, so an identifier never reveals that something is there.
        </p>
        <p>
          Shell commands and extension code run inside an operating-system cage: bubblewrap on
          Linux, the seatbelt profile on macOS, or a restricted token on Windows. The cage gives the
          command the workspace and little else - the user&apos;s home directory is not visible, and
          the network is off when the deployment says so. A conversation can also ask for a stricter
          mode, so one conversation can be locked down without changing the deployment.
        </p>
        <p>
          When DeepSpace runs on its own local database, it signs you in as the local operator with
          no password at all: the machine is the boundary. Stored credentials and session records
          are encrypted at rest. Secrets never reach a tool: a command and an extension receive the
          paths they need and none of the secrets.
        </p>
      </DocsSection>
      <DocsSection title="Context and token diagnostics">
        <p>
          The composer keeps two scopes visible: the latest serialized context sent to the provider
          and the cumulative serialized input/output estimate for the whole DeepSpace turn. Tool
          calls and recovery rounds can make the turn total larger than the latest request. These
          local estimates use a provider-neutral serialization because each model family has its own
          tokenizer.
        </p>
        <p>
          When an adapter returns usage, the panel shows the provider&apos;s exact input, output,
          cache-read, and cache-write fields and labels them as the latest reported model round.
          When every round reports a field, DeepSpace also shows the exact provider turn total;
          otherwise it marks that field incomplete. Codex, hosted OpenAI-compatible providers,
          Anthropic, Gemini, LM Studio, and Ollama are normalized into the same view. Local
          providers that do not return usage remain marked as unreported; DeepSpace does not invent
          a token count for them. Cache eligibility is also kept separate from a confirmed provider
          cache read.
        </p>
      </DocsSection>
      <DocsSection title="Choose a model in DeepSpace">
        <p>
          A conversation either names the model it runs on, or lets DeepSpace choose. The choice
          belongs to the conversation, so it is remembered: reopen the conversation tomorrow and the
          same model is waiting. The choice can be changed at any time, and it applies from the next
          turn. A manual choice may name any model you are allowed to use, not only the one the
          workspace was assigned.
        </p>
        <p>
          When DeepSpace chooses, the rule is explainable rather than random: a turn with an image
          wants a model that reads images, a turn that calls tools wants one that calls tools, and a
          long conversation wants one whose context holds it. The same turn always picks the same
          model. The composer shows a <strong>Let DeepSpace choose</strong> switch for this, and the
          model in force is always named in the composer.
        </p>
        <p>
          The model picker searches across available models from your connected chat providers. It
          groups results under each provider&apos;s display name, sorts provider groups and model
          names alphabetically, and lets you search by provider, model name, model ID, or
          quantization. The first provider group opens by default; opening another group closes the
          previous one. The selected model is marked within its provider group.
        </p>
        <p>
          The Think menu follows the selected model&apos;s advertised reasoning levels. For a local
          Codex CLI account, DeepSpace reads the per-model catalog, including Codex&apos;s{" "}
          <code>minimal</code> and <code>ultra</code> levels, and sends the selected model&apos;s
          native value. Other safe levels advertised by a model are shown with readable labels. The
          browser ChatGPT model catalog may omit per-model effort metadata; when it does, DeepSpace
          uses the existing OpenAI reasoning profile and does not present it as an exact
          account-specific list.
        </p>
        <p>
          Other providers use the selected model&apos;s verified capability profile or the effort
          levels advertised by its model catalog. LM Studio&apos;s model catalog can provide native
          reasoning options, and Ollama&apos;s model detail endpoint provides each installed
          model&apos;s named thinking values or On/Off support. Models without reliable metadata
          keep their provider default. If the selected model&apos;s metadata is missing or stale,
          DeepSpace refreshes that provider&apos;s catalog in the background and updates the menu
          when it completes. The configured default and current chat assignment are included even
          before their first model-catalog cache entry exists. For example, NVIDIA NIM Nemotron 3
          Ultra offers Off, Medium, and High; Nemotron 3 Super offers Off, Low, and High. DeepSpace
          sends the provider&apos;s native request values for those choices. When a model&apos;s
          capabilities remain unknown, the menu shows the provider default instead of suggesting
          unsupported levels. If a model always reasons and cannot disable that behavior, DeepSpace
          shows its available levels or On without offering a misleading Off choice.
        </p>
      </DocsSection>
      <DocsSection title="Provider health and conversation details">
        <p>
          The compact provider-health summary is based on your recent DeepSpace usage, not a live
          connection check. Expand it to see up to the latest 1,000 recorded requests by provider
          and model, including sample count, failure rate, and p50/p95 latency. Both latency
          percentiles use the same sample and include failed requests. P50 is the median and p95 is
          linearly interpolated from the 95th percentile position. The summary refreshes after a
          request is recorded and when realtime reconnects. If there are no samples yet, DeepSpace
          says <strong>No recent usage yet</strong>. A dash means a valid percentile pair was
          unavailable; DeepSpace does not display a p95 value below p50 as valid.
        </p>
        <p>
          The expanded details also show the selected conversation&apos;s existing Conversation ID,
          which you can copy for support. It is the same ID used by the chat system; there is no
          separate Chat ID or DeepSpace ID. The empty-conversation sentinel is not shown as a real
          support ID.
        </p>
      </DocsSection>
      <DocsSection title="Response speed and first-token time">
        <p>
          While a reply is streaming, the composer shows a live output-token estimate and an
          estimated tokens-per-second rate. The live estimate includes answer, reasoning, and
          streamed function-argument chunks and refreshes as chunks arrive; it is intentionally
          marked as an estimate because the provider tokenizer and final usage are not available
          yet. Completed DeepSpace replies show output speed, end-to-end TTFT, and provider
          first-output time beside the response actions. End-to-end TTFT runs from the server
          starting the DeepSpace request to the first visible answer text. It includes routing,
          context preparation, provider waiting, and any reasoning or tool work before the answer.
          Provider first-output time starts when the first provider request begins and ends when the
          server receives its first output event. It includes network and connector overhead; Codex
          also includes the local desktop relay, so it is not the model vendor&apos;s internal
          compute time.
        </p>
        <p>
          Output speed divides exact provider-reported completion tokens by the measured interval
          between the first and last output events in each generation round. Provider counts may
          include hidden reasoning or tool-call tokens, but DeepSpace never displays reasoning text
          in this metric. If exact usage is missing, the provider sends only one output event, or a
          response uses a buffered fallback, speed is shown as unavailable instead of being guessed
          from text. The tooltip explains why. These measurements are saved with the reply and
          remain visible when you reopen its conversation.
        </p>
      </DocsSection>
      <DocsSection title="Use files and images in a chat">
        <p>
          Attach files to a message when you want DeepSpace to use them as context. The selected
          model can use the file-reading tools that fit your request, including reading extracted
          text, searching a longer document, comparing files, or analyzing tabular data. DeepSpace
          checks that attached files belong to your account and conversation before using them.
        </p>
        <p>
          The composer&rsquo;s attachment buttons cover the usual ways in: the paperclip picks files
          from your device, the camera takes a photo, the folder attaches a file you already keep in
          your Library, and the clipboard button pastes what your system clipboard holds. An image
          on the clipboard becomes an attachment, and text on it becomes part of the message.
          Dragging a file onto the composer and pressing <code>Ctrl</code> + <code>V</code> work the
          same way. A browser that refuses to let the page read the clipboard says so and asks you
          to paste instead.
        </p>
        <p>
          Type <code>/</code> in the composer to filter slash-command suggestions. Choosing a
          suggestion can change a local composer setting, call an authenticated command endpoint, or
          insert the command into the draft so you can review its arguments. The result depends on
          the command; a success message does not always mean the implied action was persisted.
        </p>
        <p>
          Images are sent directly to the model only when that model supports image input. If it
          does not, DeepSpace uses the text saved by upload-time extraction or OCR when available.
          If a model explicitly rejects an image, DeepSpace retries once without the image and uses
          saved OCR text. If visual input is unavailable and extraction found no readable text, the
          attachment shows that status and the assistant is told not to guess. Very large image sets
          may be limited.
        </p>
        <p>
          An attachment becomes ready as soon as its private file is stored. Text extraction and OCR
          then continue in the background; the composer shows “Uploaded · reading text” while that
          work is pending. Supported images can be sent to a model with visual input before OCR
          finishes. For other files, DeepSpace reports pending extraction instead of treating
          missing text as proof that the file is empty. When processing finishes, the attachment
          shows whether text was extracted, OCR was used, no readable text was found, or extraction
          was unavailable. Short whole-file reads use saved text directly; targeted questions and
          large documents can use document search.
        </p>
      </DocsSection>
      <DocsSection title="Quote selected text with Ask DeepSeek">
        <p>
          Select text in a reply, a note, or another DeepSpace surface and choose{" "}
          <strong>Ask DeepSeek</strong> from the small button above the selection. The passage goes
          into the composer as a quote, and the composer takes focus. Nothing is sent until you add
          your question and submit the turn.
        </p>
        <p>
          In the desktop app, right-clicking selected text offers the same{" "}
          <strong>Ask DeepSeek</strong> action in the native menu, beside the normal copy, cut,
          paste, and selection controls. The action is available while the conversation&rsquo;s
          composer is on screen. A selection longer than the composer&rsquo;s 4,000-character limit
          is shortened with an ellipsis.
        </p>
      </DocsSection>
      <DocsSection title="Choose how the agent works, and where it works">
        <p>
          The composer carries two menus beside the sandbox mode. <strong>Workspace</strong> names
          the directory the conversation works in: the files the panel lists, the directory a
          terminal starts in, and the place the agent&rsquo;s file and shell tools write. Pick
          another workspace to move the conversation into it, or choose{" "}
          <strong>Add workspace…</strong> to make a new one. <strong>Agent mode</strong> names how
          the agent works: <em>Standard</em> uses every tool the policy allows,{" "}
          <em>Programmatic tool calling</em> lets the agent write one program that calls the tools,{" "}
          <em>Minimal</em> limits it to read-only tools, and <em>Creator</em> gives it the notes,
          Library, and artifacts tools. The mode in force is marked, and the menu explains each one.
        </p>
        <p>
          The mode and the workspace belong to the conversation, so two conversations can work in
          different ways and different directories at the same time. Changing either takes effect
          for the turns that follow.
        </p>
      </DocsSection>
      <DocsSection title="Work beside the chat: files, terminal, and browser">
        <p>
          An empty conversation offers three cards: <strong>Workspace files</strong>,{" "}
          <strong>New terminal</strong>, and <strong>Browser</strong>. Each one opens the side panel
          on that surface, so the tools a task needs are one click away instead of hidden behind a
          menu. The same panel is reachable at any time from the composer.
        </p>
        <p>
          <strong>Workspace files</strong> shows the files of the conversation&rsquo;s own
          workspace. Folders expand in place, a file opens with its content, and the path shown
          above the list is the directory the panel is reading. A conversation that has not started
          yet has no workspace, so the cards stay disabled until it has one.
        </p>
        <p>
          <strong>New terminal</strong> opens a persistent shell session in that workspace, under
          the shell the host reports as available. The server refuses a shell the host cannot run.
          The panel is a real interactive terminal: ANSI colors and cursor movement render in the
          terminal emulator, keyboard input including Ctrl and Alt sequences is sent immediately,
          and resizing the panel resizes the server-side PTY. A session keeps running between
          visits, and the agent can open its own terminals in the same workspace, so you can watch
          the work it does.
        </p>
        <p>
          Workspace surfaces stay in one horizontal tab row. Use <strong>+</strong> to open another
          surface; choosing <strong>Terminal</strong> opens a new bash terminal tab and session.
          Inside a terminal, each session has its own browser-style tab in one horizontal row. Its
          pinned <strong>+</strong> opens the available shell choices and starts that shell as a new
          selected tab; the row scrolls horizontally when full. Each session tab has its own close
          control. The panel opens and closes as a rounded drawer, and its tab content follows the
          current light or dark theme.
        </p>
        <p>
          <strong>Browser</strong> opens a live Chromium page in the Electron desktop app. You can
          use the page directly with the pointer, keyboard, wheel, forms, and normal responsive
          layout; enter an HTTP(S) address to visit external websites. Browser pages run separately
          from Kinesis and cannot access the app&rsquo;s renderer bridge. In a web deployment, the
          optional browser runtime uses a screenshot with simulated click and keyboard controls; if
          that runtime is unavailable, a sandboxed frame is used and some sites may refuse to load.
          The browser controls keep back, forward, and reload on the active page.
        </p>
        <p>
          The workspace also answers the keyboard. <strong>Ctrl</strong> + <strong>\\</strong>{" "}
          switches the split view, <strong>Ctrl</strong> + <strong>Alt</strong> +{" "}
          <strong>Enter</strong> fills the screen and leaves it again, and <strong>Ctrl</strong> +{" "}
          <strong>Alt</strong> + <strong>B</strong> collapses or opens the sidebar. The buttons in
          the header show the same shortcuts.
        </p>
      </DocsSection>
      <DocsSection title="Rich answers, charts, and diagrams">
        <p>
          DeepSpace keeps normal Markdown as the source format and promotes supported fenced blocks
          into interactive surfaces. A <code>chart</code> fence accepts JSON with a title, a chart
          type (<code>line</code>, <code>bar</code>, <code>area</code>, <code>scatter</code>, or
          <code>pie</code>), and a series of labeled values. Bar charts center each category in its
          own slot and draw positive and negative values from zero. Completed charts support hover
          details, value editing, named multi-series data, left/right axes, annotations, interactive
          legends, a payload view, JSON download, and revisioned save back to the conversation. Add
          an <code>equation</code> field when a chart needs its formula shown beside the visual.
          Recalculating refreshes the chart JSON source from the same values and returns to the
          visual view. If the revision cannot be saved, the editor stays open so you can retry.
          Optional
          <code>x_label</code> and <code>y_label</code> fields appear as axis titles.
        </p>
        <p>
          Use Mermaid for flowcharts, sequence diagrams, UML, architecture, business models, and
          schedules such as Gantt charts. Gantt source can use a <code>gantt</code> fence or a
          <code>mermaid</code> fence beginning with <code>gantt</code>; make the{" "}
          <code>dateFormat</code>
          match task dates (for example, <code>YYYY-MM-DD</code> for <code>2026-01-05</code>).
          Mermaid diagrams include copy, Save artifact, JSON and Mermaid-source downloads, plus
          SVG/PNG/PDF exports. SVG stays vector-based; PNG and PDF use the SVG viewBox and render at
          up to 2× resolution within browser canvas limits. Labels use native SVG text so raster
          exports remain self-contained. UML class diagrams and Gantt schedules also expose
          structured controls that regenerate the Mermaid source. Use a <code>card</code> fence for
          a finding, recommendation, source, or media summary; cards can contain safe Markdown,
          metrics, an approved image URL, a source link, copy/download controls, and explicit
          actions. External URLs must come from an authorized search or read result. Card tones are
          info, success, warning, error, or neutral; common model labels such as positive and
          caution are normalized automatically. In chat, chart, card, graph, diagram, and gallery
          fences appear as compact preview controls; selecting one opens its visual in a tab in the
          right-side panel. Chart edits from that preview save to the conversation and retain their
          revision when you switch tabs. Raw HTML and scripts are not rendered.
        </p>
        <p>
          A <code>graph</code> fence opens the portable canvas editor: nodes can be moved and
          resized, connected, grouped, aligned, zoomed, or annotated with freehand paths, then
          copied or downloaded as DeepSpace <code>.draw.json</code>; that portable JSON is not an
          Excalidraw file. You can import the same format directly into the chat canvas. Mermaid
          source can be downloaded as <code>.mmd</code> or edited in place, which makes UML,
          business-model, and Gantt diagrams practical inside the chat and notes. A{" "}
          <code>gallery</code> fence creates a safe image sequence with captions, next/previous
          controls, source links, and downloads. DeepSpace copies usable raster images into private
          conversation storage so previews and exports do not rely on third-party CORS. These
          temporary copies expire after 30 days; choose <strong>Save image to Library</strong> to
          keep a photo. Temporary copies stay out of the regular Library list and are removed by
          scheduled storage cleanup. Visual revisions update the authenticated message and active
          note. If a visual is saved as a Library artifact, later chat, note, or artifact edits
          advance its version and synchronize the revision to the linked views. Delayed note
          refreshes preserve the latest saved visual revision; conflicting edits from another
          session are reported so the note can be reloaded. Providers may use a generic
          <code>json</code> fence for these same payloads; DeepSpace recognizes unambiguous card,
          chart, graph, and gallery JSON automatically. Invalid visual JSON is kept as plain code
          instead of being executed. A missing image or non-image URL shows a recoverable fallback
          and does not terminate the answer. JSON, SVG, PNG, and PDF exports are available for
          visual blocks; gallery SVG/PNG exports embed owned images when available and show a
          placeholder for a missing image. PNG/PDF export strips external SVG resources before
          rasterization; if a browser still blocks rasterization, the error is shown inline instead
          of escaping as an exception. Saved rich blocks in notes are restored as rendered visuals
          when the note is reopened, so the note preview does not fall back to raw visual-fence
          code.
        </p>
        <p>
          Markdown tables and completed rows render while the answer streams. An unfinished final
          row appears once its cells arrive. Tables include copy and CSV/XLSX export controls. In
          DeepSpace, with a conversation open, choose <strong>Save to Library</strong> to store a
          table as a private, versioned visual artifact that can be reopened from the Library. If
          clipboard access is blocked, DeepSpace tries a browser fallback and shows an error if
          copying still cannot complete. Export and Library-save failures are also reported beside
          the table controls.
        </p>
        <pre className="overflow-x-auto rounded-xl border border-white/10 bg-black/20 p-4 text-xs leading-6">
          <code>{`\`\`\`chart
{"title":"Quarterly revenue","chart_type":"line","equation":"y = mx + b","series":[{"label":"Q1","value":12},{"label":"Q2","value":19}]}
\`\`\`

\`\`\`chart
{"title":"Model Profile","chart_type":"radar-chart","series":[{"label":"Speed","value":90},{"label":"Accuracy","value":94},{"label":"Cost","value":78}]}
\`\`\`

\`\`\`card
{"title":"Decision brief","tone":"success","content":"**Ship** the verified workflow.","metrics":[{"label":"Confidence","value":"92%"}]}
\`\`\``}</code>
        </pre>
        <p className="text-muted-foreground mt-3 text-sm">
          DeepSpace charts support <code>line</code>, <code>bar</code>, <code>area</code>,{" "}
          <code>scatter</code>, <code>pie</code>, <code>radar-chart</code>, <code>gauge-chart</code>
          , and <code>stat-row</code>. Fenced <code>card</code> and <code>widget</code> blocks also
          render shared rich cards (<code>weather-card</code>, <code>twitter-card</code>,{" "}
          <code>pricing-card</code>, <code>github-stars-button</code>, <code>author-tooltip</code>,{" "}
          <code>holo-card</code>, <code>raised-button</code>, <code>email-compose</code>, and{" "}
          <code>calendar-event</code>). Web search results render in tabbed{" "}
          <strong>All / Web / Images / News</strong> views, and the Memory panel includes a{" "}
          <strong>List | Graph</strong> 3D/2D Knowledge Graph explorer. Every user and assistant
          message also supports <strong>Time-machine revert</strong> to preview unified file diffs,
          selectively restore specific files, optionally rewind later messages, or undo the last
          revert. If the app closes or a provider fails mid-turn, DeepSpace saves a durable step
          checkpoint and turns the composer <strong>Send</strong> button into{" "}
          <strong>Resume</strong> so you can continue on the exact same conversation. Use{" "}
          <strong>Hand off / Move session…</strong> in the workspace menu to move or fork an active
          session into a new Git worktree branch or another workspace directory with a handoff
          context summary, or click any diff line in the side panel to attach inline PR-style review
          comments to the composer. You can also launch the interactive Terminal TUI from any folder
          (<code>python3 -m app.deepspace.cli</code>) or use inline mini mode with{" "}
          <code>python3 -m app.deepspace.cli mini</code>; both share conversations and history with
          the Desktop/Web app and support <code>/btw</code>. To connect another AverQel machine,
          issue a short-lived code with <code>deepspace pair issue</code> and consume it on the
          other machine with <code>deepspace pair consume --code CODE --name NAME</code>. Paired
          machines can be listed or removed with <code>deepspace machine</code> commands; tools can
          target a paired workspace with <code>machine-name:~/path</code>. Press <code>Cmd+K</code>{" "}
          or <code>Ctrl+K</code> anywhere to open the Global Command Menu.
        </p>
      </DocsSection>
      <DocsSection title="Ask an ephemeral side question">
        <p>
          Choose <strong>BTW</strong> or press <code>Cmd+Shift+B</code> / <code>Ctrl+Shift+B</code>
          to open a side panel linked to the active conversation. You can also highlight text in a
          DeepSpace reply and choose <strong>Ask BTW</strong>, or enter{" "}
          <code>/btw your question</code>
          in the composer. The side panel uses recent conversation context and the selected text
          when available. Its questions and answers stay in the panel and are not added to the main
          conversation history. Use it for a quick clarification, then continue the main thread when
          you are ready.
        </p>
      </DocsSection>
      <DocsSection title="Share a conversation">
        <p>
          Use <strong>Copy link</strong> in the conversation list to copy the address of the
          conversation you are in. Opening that address opens the same conversation, so a link can
          be pasted into a chat, a ticket, or a browser. The link names one conversation, and a link
          that names a conversation you cannot open leaves the page in its normal empty state.
        </p>
        <p>
          In the desktop app the copied address points at the local server the app runs, so it opens
          on that machine. The web deployment produces a normal shareable address.
        </p>
        <p>
          If a selected conversation is no longer available, DeepSpace clears that selection and
          shows a notice. Choose another saved conversation or start a new chat; this recovery step
          does not delete conversation data.
        </p>
      </DocsSection>

      <DocsSection title="Prompt and queue status">
        <p>
          Replies with saved versions have previous and next controls. Choosing a version shows it
          immediately and saves it as the active reply; all saved versions remain available. If
          saving the selection fails, DeepSpace reloads the saved reply. When you switch
          conversations, the old thread is temporarily read-only until the selected history loads. A
          background run continues on the server and can reconnect when you return to its chat. If
          history cannot be loaded, use <strong>Try again</strong> to retry without replacing the
          thread you were viewing.
        </p>
        <p>
          Use <strong>Regenerate</strong> on a saved reply to start a fresh generation for that
          response. DeepSpace keeps the previous reply as a version, uses the saved prompt and its
          Library attachments, and queues the work with the rest of the conversation. You can
          regenerate while another reply is running; the current reply remains visible until the
          regeneration starts. Regenerating an older reply uses only the conversation context that
          came before that reply. If the browser reconnects or the app is reopened, the response
          continues from its saved event stream. A queued regeneration can be canceled, but its
          source prompt cannot be edited.
        </p>
        <p>
          The message field grows with multiline text up to five visible rows; longer drafts scroll
          inside the field.
        </p>
        <p>
          After you send a message, focus returns to the composer so you can start the next one
          without clicking the field. In a conversation, press Arrow Up with an empty draft or at
          its beginning to recall earlier sent prompts. Arrow Down moves forward and restores your
          unsent draft. Inside a multiline draft, the arrow keys continue moving the text cursor;
          suggestion menus keep their own arrow-key controls.
        </p>
        <p>
          If you scroll more than 240 pixels above the latest message, a down-arrow appears just
          above the composer. Select it to move smoothly to the end of the conversation. It stays
          visible until you are near the bottom, and follows your reduced-motion setting.
        </p>
        <p>
          When a new turn starts, DeepSpace follows the latest message as the reply streams in. The
          follow stays smooth as text and activity panels grow. Scroll up to read earlier messages
          and it pauses without pulling you back; return to the latest message or send a new turn to
          resume following.
        </p>
        <p>
          For a saved conversation, DeepSpace stores each turn in its durable queue before a
          background worker starts it. While your current turn is waiting in that queue, its
          activity panel says <strong>Queued</strong>. After a worker claims it, the panel changes
          to <strong>Thinking &amp; activity</strong>. The composer queue is for other pending
          turns, so the current prompt is not listed there a second time.
        </p>
        <p>
          A failed prompt is not queue work. Its error stays in the conversation, and the queue
          continues with prompts that are waiting. The composer shows only queued prompts and their
          Edit, Steer, and Remove actions; detailed failure text stays in the conversation error
          card and is never copied into the message field or queue controls. A manually paused queue
          remains a separate explicit control state.
        </p>
        <p>
          If a prompt remains queued, the worker has not claimed it yet. Workspace administrators
          should check DeepSpace worker availability; users can keep other pending prompts in the
          composer queue while they wait. A queued prompt is shown as active only after a worker
          claims it, and the chat reconnects after that state change. If a worker claims a prompt
          just before you choose <strong>Steer</strong>, the queue refresh explains that it has
          already started; a running prompt cannot be reordered.
        </p>
        <p>
          A queue submission that meets a temporary service interruption is retried once; if it
          still cannot be saved, the draft stays in the composer and the error explains what
          happened. An initial stream HTTP error also gets one retry, then automatic reconnect stops
          so the activity panel does not stay live through a retry loop. This reports a connection
          failure; it does not confirm that an already-started server worker stopped. Reopen the
          conversation after service recovers to attach to its saved run. When you stop a running
          response, the activity panel waits briefly for the server confirmation. If that terminal
          event is unavailable, it stops the local timer and reloads saved history so an interrupted
          worker cannot remain displayed as running.
        </p>
        <p>
          Use <strong>Edit</strong> beside a queued prompt to bring it back into the composer.
          Saving updates that same queue entry and keeps its place in line; canceling restores the
          text you had in the composer before editing. Existing Library attachments remain on the
          queued prompt. A prompt cannot be edited after a worker starts it, or after it fails; in
          those cases the edited text stays in the composer and a failed prompt can be retried as a
          separate attempt.
        </p>
        <p>
          If a turn fails, DeepSpace keeps its error and advances to the next queued prompt. Use
          <strong> Retry</strong> on the red error card to create a new attempt from the exact saved
          prompt and its original Library attachments. It resumes from a saved checkpoint when one
          is available; if that checkpoint has expired, DeepSpace restarts the saved prompt and
          completed external actions could run again. A manually paused queue remains independent of
          a failed turn.
        </p>
        <p>
          If a background worker stops unexpectedly, DeepSpace closes the old live stream, keeps any
          partial text, and marks the turn as retryable instead of leaving it labeled as running.
          Use <strong>Retry</strong> or <strong>Regenerate</strong> to start a new attempt.
        </p>
        <p>
          When DeepSpace resumes a clarification, approval, or failed run, it restores the original
          saved task even if it is older than the normal chat context window. Some providers also
          require private continuation data after a tool call; DeepSpace stores that data encrypted
          for resuming and does not return it in chat history.
        </p>
        <p>
          When a response creates a saved task plan, a collapsible task drawer appears immediately
          above the composer. It opens as the plan is created, shows each task&apos;s live status,
          and can be collapsed to a one-row progress summary that keeps the active task and its
          running indicator visible. The task drawer is the single place that shows plan progress.
          <strong>Thinking &amp; activity</strong> shows provider status and tool activity.
          Provider-supplied reasoning text streams there as it arrives, and a reasoning-token count
          appears when the provider reports one. DeepSpace asks Codex for its reasoning summary, but
          the provider decides what summary text to return. The panel opens automatically when a
          saved turn has content and can be collapsed from its header. DeepSpace checks the saved
          task ledger before it reports the final answer.
        </p>
        <p>
          <strong>Plan mode</strong> asks DeepSpace to design before it acts. Turn it on with the
          plan button beside the composer, and DeepSpace researches and inspects without changing
          anything, then presents a plan for your review. Approve the plan to start the work, or ask
          for changes and DeepSpace revises it. The mode belongs to the conversation, so it stays on
          for the next message.
        </p>
        <p>
          The <strong>agent tree</strong> button shows the child agents a conversation delegated to
          and the shape of that delegation, so you can see which work ran in parallel and which
          agent started it. It opens as an overlay above the conversation and leaves your current
          scroll position in place.
        </p>
        <p>
          DeepSpace can run one program that calls its tools as ordinary function calls, which
          replaces a long chain of round trips with a single step. The program runs in a confined
          sandbox with no network, so every piece of data it uses has to come from a tool call.
        </p>
        <p>
          A tool result that is far larger than the context window is offloaded to durable storage
          instead of being truncated. DeepSpace shows a preview and the model can read the complete
          result back when it needs it.
        </p>
        <p>
          Error headings describe the failure type. <strong>Request rejected</strong> means the
          provider received but refused the request, while <strong>Provider unavailable</strong>
          means a provider timeout or server outage. A request rejection usually needs the provider
          message or selected model settings to be checked; waiting alone may not fix it.
        </p>
      </DocsSection>
      <DocsSection title="The runtime status panel">
        <p>
          Settings holds a DeepSpace panel that shows what the deployment has turned on, and what
          the agent will be allowed to do on this host: the sandbox backend and whether the
          operating-system cage is active, whether the network is allowed inside it, the permission
          mode, the approval mode, the parallel tool budget, the spill threshold, the local shell
          tools, programmatic tool calling, plan mode, the Agent Client Protocol bridge, how the
          model is chosen, named teammates, and the remote runtime.
        </p>
        <p>
          The panel is worth reading before a task that touches the machine. It reports the host
          that will run the commands, not only the configuration file, and it says plainly when no
          cage is available - in that case the local shell tools run with inspection only, and
          installing bubblewrap on Linux, or running on macOS, is what confines them.
        </p>
      </DocsSection>
      <DocsSection title="The full DeepSpace manual">
        <p>
          This page is the short guide. The manual in <code>backend/docs/deepspace/</code> is the
          long one: one numbered chapter per subject, each with the use case, why it matters, how it
          works, and what to watch for. It is written for the person reading it, not for the code.
        </p>
        <p>
          <Link className="text-primary underline" href="/documentation/deepspace-manual">
            Read the full DeepSpace manual in the app
          </Link>
        </p>
        <ul className="list-disc space-y-2 pl-6">
          <li>
            <strong>01-02:</strong> what DeepSpace is, and the agentic loop - one turn, phase by
            phase.
          </li>
          <li>
            <strong>03-06:</strong> parallel execution, delegation and subagents, teammates and the
            swarm, and background work.
          </li>
          <li>
            <strong>07-08:</strong> the session log and the trajectory, and how the model is chosen.
          </li>
          <li>
            <strong>09-12:</strong> the tool catalogue, dynamic tool discovery, the native tool
            surface, and hooks.
          </li>
          <li>
            <strong>13-18:</strong> the sandbox, terminals and the remote runtime, workspaces and
            files, the in-app browser, extensions and plugins, and MCP connectors.
          </li>
          <li>
            <strong>19-21:</strong> the composer and the Start screen, security and encryption, and
            the agent modes.
          </li>
          <li>
            <strong>22-25:</strong> the settings reference, the local port map, operations and
            troubleshooting, and the glossary.
          </li>
        </ul>
      </DocsSection>
      <DocsSection title="DeepSpace guides">
        <ul className="list-disc space-y-2 pl-6">
          <li>
            <Link className="text-primary underline" href="/documentation/deepspace-library">
              DeepSpace Library
            </Link>
          </li>
          <li>
            <Link className="text-primary underline" href="/documentation/editor-files">
              Notes and editor
            </Link>
          </li>
          <li>
            <Link className="text-primary underline" href="/documentation/web-research">
              Web research
            </Link>
          </li>
          <li>
            <Link className="text-primary underline" href="/documentation/sandbox">
              Sandbox and data analysis
            </Link>
          </li>
          <li>
            <Link className="text-primary underline" href="/documentation/artifacts">
              Artifacts and exports
            </Link>
          </li>
          <li>
            <Link className="text-primary underline" href="/documentation/automation">
              Schedules and automation
            </Link>
          </li>
          <li>
            <Link className="text-primary underline" href="/documentation/memory-workspace">
              Memory
            </Link>
          </li>
        </ul>
      </DocsSection>
      <DocsSection title="Availability and limits">
        <p>
          DeepSpace behavior depends on a configured model provider. Tool use is constrained by
          connection ownership, provider and tool policy, approval settings, and backend
          authorization. A model response is not itself proof that an external action completed;
          review the tool result or generated artifact status shown in the app.
        </p>
        <p>
          Durability and feature availability depend on the running API, database, workers, and any
          optional services used by a particular action. This guide does not claim a deployment is
          production-ready solely because the feature exists in the repository.
        </p>
      </DocsSection>
    </DocsShell>
  );
}
