# Third-Party Notices and Open-Source Attributions

AverQel Kinesis is licensed under the [Apache License, Version 2.0](LICENSE).
Third-party components remain subject to their own license terms and notices.
This file inventories direct dependency roots declared by the checked-in
runtime manifests. It is not a complete software bill of materials: transitive
dependencies, platform libraries, bundled model files, and every upstream
copyright/license text are not reproduced here. The JavaScript lockfiles
record resolved JavaScript dependencies. Python direct versions are pinned in
the requirements files, but the repository has no Python lockfile for the full
transitive resolution. Upstream package distributions provide the authoritative
license notices.

## Privacy and network behavior

AverQel Kinesis is a local desktop application, but it is not an air-gapped
application. It can make network requests to model providers, MCP services, and
other integrations that the user or operator configures. Those services handle
the requests under their own terms.

OpenTelemetry export is disabled by default. The backend's `otel_enabled` and
`deepspace_telemetry_enabled` settings default to `false`. When enabled,
instrumented request spans are sent to the `otel_exporter_otlp_endpoint`
setting, which defaults to `http://otel-collector:4317`; operators can override
the endpoint and headers. DeepSpace session spans and configured event
summaries use their separately configured OTLP endpoints, and console export
can also be enabled. The checked-in defaults do not point telemetry to an
AverQel-maintained endpoint. Review
[`backend/docs/deepspace/28-session-telemetry.md`](backend/docs/deepspace/28-session-telemetry.md)
before enabling export.

## Direct dependency inventory

These are direct package roots, not every resolved transitive component. See
the manifests and lockfiles or pinned requirements files for versions and
optional/platform-specific markers. Each package's own license and copyright
notices remain authoritative.

### Frontend runtime dependencies

Declared in [`frontend/package.json`](frontend/package.json), with exact
resolution in [`frontend/pnpm-lock.yaml`](frontend/pnpm-lock.yaml):

`@blocknote/code-block`, `@blocknote/core`, `@blocknote/mantine`,
`@blocknote/react`, `@codemirror/lang-cpp`, `@codemirror/lang-css`,
`@codemirror/lang-go`, `@codemirror/lang-java`,
`@codemirror/lang-javascript`, `@codemirror/lang-json`,
`@codemirror/lang-markdown`, `@codemirror/lang-python`,
`@codemirror/lang-rust`, `@codemirror/lang-sql`, `@codemirror/lang-xml`,
`@codemirror/lang-yaml`, `@codemirror/state`, `@codemirror/view`,
`@tailwindcss/typography`, `@tiptap/extension-image`,
`@tiptap/extension-link`, `@tiptap/extension-table`,
`@tiptap/extension-table-cell`, `@tiptap/extension-table-header`,
`@tiptap/extension-table-row`, `@tiptap/extension-text-align`,
`@tiptap/extension-underline`, `@tiptap/pm`, `@tiptap/react`, `@types/katex`,
`@types/react-katex`,
`@tiptap/starter-kit`, `@uiw/react-codemirror`, `@xterm/addon-fit`,
`@xterm/xterm`, `docx`, `exceljs`, `framer-motion`, `html2canvas`, `jspdf`,
`katex`, `lucide-react`, `marked`, `mermaid`, `next`, `qrcode`, `react`,
`react-dom`, `react-hot-toast`, `react-katex`, `react-markdown`,
`rehype-katex`, `remark-gfm`, `remark-math`, `vega`, and `vega-lite`.

### Desktop shell and packaging dependencies

Declared in [`applications/desktop/package.json`](applications/desktop/package.json),
with exact resolution in
[`applications/desktop/pnpm-lock.yaml`](applications/desktop/pnpm-lock.yaml):

Runtime: `electron-updater`. Shell/packaging: `electron` and
`electron-builder`.

### Backend runtime dependencies

Declared and version-pinned in
[`backend/requirements.txt`](backend/requirements.txt). Platform markers select
some packages or versions by operating system and architecture:

`fastapi`, `starlette`, `uvicorn`, `playwright`, `pydantic`,
`pydantic-settings`, `jsonschema`, `SQLAlchemy`, `alembic`, `Mako`, `psycopg`,
`redis`, `celery`, `click`, `composio`, `python-json-logger`, `APScheduler`,
`croniter`, `python-multipart`, `PyJWT`, `argon2-cffi`, `cryptography`,
`uuid6`, `boto3`, `botocore`, `s3transfer`, `pypdf`, `python-docx`, `lxml`,
`defusedxml`, `python-pptx`, `openpyxl`, `duckdb`, `polars`, `pillow`,
`pytesseract`, `paddlepaddle`, `paddleocr`, `rapidocr`, `pypdfium2`, `pgvector`,
`tenacity`, `prometheus-client`, `psutil`, `msgpack`, `pyasn1`, `Authlib`,
`opentelemetry-api`, `opentelemetry-sdk`,
`opentelemetry-exporter-otlp-proto-grpc`, `pyotp`, `httpx`, `httpcore`,
`anyio`, `oauthlib`, `urllib3`, `idna`, `soupsieve`, `mcp`, `semver`,
`sentence-transformers`, `transformers`, `huggingface-hub`, `torch`,
`tokenizers`, `onnxruntime`, `python-magic`, `langdetect`, `aiohttp`,
`pywebpush`, `protobuf`, `fpdf2`, `beautifulsoup4`,
`google-api-python-client`, `google-auth-oauthlib`,
`google-auth-httplib2`, `httplib2`, `PyGithub`, `websockets`, `pywinpty`,
`fakeredis`, `qdrant-edge-py`, and `sqlite-vec`.

### Build and test dependency roots

The frontend's build and test dependencies are declared in
[`frontend/package.json`](frontend/package.json) and resolved in
[`frontend/pnpm-lock.yaml`](frontend/pnpm-lock.yaml):

`@playwright/test`, `@tailwindcss/postcss`, `@testing-library/jest-dom`,
`@testing-library/react`, `@types/jsdom`, `@types/node`, `@types/qrcode`,
`@types/react`, `@types/react-dom`, `@vitest/coverage-v8`,
`babel-plugin-react-compiler`, `eslint`, `eslint-config-next`, `jsdom`,
`prettier`, `prettier-plugin-tailwindcss`, `tailwindcss`, `typescript`,
`vite`, `vite-tsconfig-paths`, and `vitest`.

Backend test/development tools are declared in
[`backend/requirements-dev.txt`](backend/requirements-dev.txt):
`pytest`, `pytest-asyncio`, `pytest-cov`, `pytest-xdist`, `mypy`,
`types-PyYAML`, `ruff`, `black`, `bandit`, `pip-audit`, `safety`,
`setuptools`, `wheel`, `reportlab`, and `asyncssh`. The backend freezer is
declared in [`backend/requirements-build.txt`](backend/requirements-build.txt):
`pyinstaller`.

## Selected upstream license references

The following examples identify major upstream projects used by the app; this
table is intentionally not a substitute for the direct inventory above or the
individual package notices.

| Project               | Origin or maintainer                                                                     | License reference                   | Upstream                                                                              |
| --------------------- | ---------------------------------------------------------------------------------------- | ----------------------------------- | ------------------------------------------------------------------------------------- |
| Electron              | OpenJS Foundation and contributors                                                       | MIT                                 | [electron/electron](https://github.com/electron/electron)                             |
| Next.js               | Vercel and contributors                                                                  | MIT                                 | [vercel/next.js](https://github.com/vercel/next.js)                                   |
| React                 | Meta and contributors                                                                    | MIT                                 | [facebook/react](https://github.com/facebook/react)                                   |
| FastAPI               | Sebastián Ramírez and contributors                                                       | MIT                                 | [fastapi/fastapi](https://github.com/fastapi/fastapi)                                 |
| SQLAlchemy            | SQLAlchemy contributors                                                                  | MIT                                 | [sqlalchemy/sqlalchemy](https://github.com/sqlalchemy/sqlalchemy)                     |
| PyTorch               | PyTorch contributors                                                                     | BSD-3-Clause and additional notices | [pytorch/pytorch](https://github.com/pytorch/pytorch)                                 |
| Sentence Transformers | UKP Lab and contributors                                                                 | Apache-2.0                          | [UKPLab/sentence-transformers](https://github.com/UKPLab/sentence-transformers)       |
| MCP Python SDK        | MCP project; originated at Anthropic and contributed to the Linux Foundation-hosted AAIF | MIT                                 | [modelcontextprotocol/python-sdk](https://github.com/modelcontextprotocol/python-sdk) |
| electron-updater      | electron-builder contributors                                                              | MIT                                 | [electron-userland/electron-builder](https://github.com/electron-userland/electron-builder) |
| qdrant-edge-py        | Qdrant contributors                                                                          | Apache-2.0                          | [qdrant/qdrant-edge](https://github.com/qdrant/qdrant-edge) |

For the license of a particular resolved package, consult that package's
metadata and included license files at the version selected by the relevant
lockfile or pinned requirements file. The desktop installer includes this
notice file at the application resource root; it does not replace notices
required by individual third-party packages.

## Trademarks

Third-party names identify their respective products and projects. Their use
here is descriptive and does not imply endorsement, sponsorship, or
affiliation. MCP's project contribution to the Agentic AI Foundation does not
by itself establish ownership of the MCP trademark; see
[`TRADEMARKS.md`](TRADEMARKS.md) for the attribution limits and current source
references.
