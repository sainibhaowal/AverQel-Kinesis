from __future__ import annotations

from typing import Literal

from .shared import (
    Any,
    Iterable,
    MCPPolicyMode,
    MCPRiskLevel,
    OAuthClientInformationFull,
    OAuthToken,
    dataclass,
    field,
    re,
)  # noqa: F401


@dataclass(frozen=True, slots=True)
class MCPToolPolicyDecision:
    """One deny-first decision shared by planning and remote execution."""

    allowed: bool
    mode: MCPPolicyMode = "blocked"
    risk_level: MCPRiskLevel = "write"
    approval_requirement: Literal["auto", "human", "block"] = "block"
    reason: str = "MCP tool is blocked by policy."

    @property
    def requires_approval(self) -> bool:
        return self.allowed and self.approval_requirement == "human"

    def metadata(self) -> dict[str, str | bool]:
        return {
            "allowed": self.allowed,
            "mode": self.mode,
            "risk_level": self.risk_level,
            "approval_requirement": self.approval_requirement,
            "reason": self.reason,
        }


@dataclass(slots=True)
class MCPCatalog:
    tools: dict[str, dict[str, Any]] = field(default_factory=dict)
    prompts: dict[str, dict[str, Any]] = field(default_factory=dict)
    resources: dict[str, dict[str, Any]] = field(default_factory=dict)
    resource_templates: dict[str, dict[str, Any]] = field(default_factory=dict)
    revision: int = 0

    @staticmethod
    def namespace(server: str, name: str) -> str:
        def clean(value: str) -> str:
            return re.sub(r"[^a-zA-Z0-9_-]", "_", value)

        return f"{clean(server)}_{clean(name)}"

    @staticmethod
    def normalize_schema(schema: Any) -> dict[str, Any]:
        value = schema if isinstance(schema, dict) else {}
        normalized = dict(value)
        normalized["type"] = "object"
        normalized["properties"] = (
            value.get("properties") if isinstance(value.get("properties"), dict) else {}
        )
        normalized.setdefault("additionalProperties", False)
        return normalized

    def replace_tools(self, server: str, tools: Iterable[dict[str, Any]]) -> None:
        prefix = f"{server}_"
        self.tools = {key: value for key, value in self.tools.items() if not key.startswith(prefix)}
        for tool in tools:
            name = str(tool.get("name") or "").strip()
            if not name:
                continue
            item = dict(tool)
            item["name"] = name
            item["exposed_name"] = self.namespace(server, name)
            item["inputSchema"] = self.normalize_schema(tool.get("inputSchema"))
            item["server"] = server
            self.tools[item["exposed_name"]] = item
        self.revision += 1

    def _replace_named(self, field_name: str, server: str, items: Iterable[dict[str, Any]]) -> None:
        current = getattr(self, field_name)
        prefix = f"{server}_"
        setattr(
            self,
            field_name,
            {key: value for key, value in current.items() if not key.startswith(prefix)},
        )
        target = getattr(self, field_name)
        for item in items:
            name = str(item.get("name") or item.get("uri") or item.get("uriTemplate") or "").strip()
            if not name:
                continue
            value = dict(item)
            value["name"] = name
            value["exposed_name"] = self.namespace(server, name)
            value["server"] = server
            target[value["exposed_name"]] = value
        self.revision += 1

    def replace_prompts(self, server: str, prompts: Iterable[dict[str, Any]]) -> None:
        self._replace_named("prompts", server, prompts)

    def replace_resources(self, server: str, resources: Iterable[dict[str, Any]]) -> None:
        self._replace_named("resources", server, resources)

    def replace_resource_templates(self, server: str, templates: Iterable[dict[str, Any]]) -> None:
        self._replace_named("resource_templates", server, templates)


class MCPRuntimeError(RuntimeError):
    """Raised when MCP-backed connector runtime work fails."""


class _InMemoryTokenStorage:
    def __init__(
        self,
        *,
        tokens: OAuthToken | None = None,
        client_info: OAuthClientInformationFull | None = None,
        on_tokens_updated: Any | None = None,
    ) -> None:
        self._tokens = tokens
        self._client_info = client_info
        self._on_tokens_updated = on_tokens_updated

    async def get_tokens(self) -> OAuthToken | None:
        return self._tokens

    async def set_tokens(self, tokens: OAuthToken) -> None:
        self._tokens = tokens
        if self._on_tokens_updated is not None:
            result = self._on_tokens_updated(tokens)
            if hasattr(result, "__await__"):
                await result

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        return self._client_info

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self._client_info = client_info
