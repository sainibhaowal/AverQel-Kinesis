"""ProviderManagementService package (façade preserving exact class & import parity)."""

from __future__ import annotations

from .assignments import ProviderManagementServiceAssignmentsMixin
from .configurations import ProviderManagementServiceConfigurationsMixin
from .discovery_and_health import ProviderManagementServiceDiscoveryAndHealthMixin
from .shared import (
    ALLOWED_SECRET_TYPES_BY_AUTH_MODE,
    MANAGED_EMBEDDINGS_PROVIDER_NAME,
    MANAGED_RERANKER_PROVIDER_NAME,
    MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE,
    SUPPORTED_PROVIDER_CATALOG,
    ApiError,
    AuditService,
    EmbeddingRequest,
    MaskedProviderSecret,
    ProviderAssignment,
    ProviderAssignmentsRepository,
    ProviderConfig,
    ProviderConfigsRepository,
    ProviderHealthCheck,
    ProviderHealthChecksRepository,
    ProviderModelCache,
    ProviderModelCacheRepository,
    ProviderModelInfo,
    ProviderRegistry,
    ProviderSecretCryptoError,
    ProviderSecretService,
    ProviderSelectionCandidate,
    SentenceTransformersEmbeddingProvider,
    Session,
    SQLAlchemyError,
    _sqlite_seed_lock,
    _sqlite_seeding_tenants,
    dataclass,
    field,
    get_settings,
    logger,
    logging,
    text,
    threading,
    urlparse,
    uuid,
    validate_codex_desktop_settings,
)  # noqa: F401  # noqa: F401  # noqa: F401


@dataclass
class ProviderManagementService(
    ProviderManagementServiceConfigurationsMixin,
    ProviderManagementServiceAssignmentsMixin,
    ProviderManagementServiceDiscoveryAndHealthMixin,
):
    db: Session

    configs: ProviderConfigsRepository = field(init=False)

    assignments: ProviderAssignmentsRepository = field(init=False)

    cache: ProviderModelCacheRepository = field(init=False)

    secrets: ProviderSecretService = field(init=False)

    health_checks: ProviderHealthChecksRepository = field(init=False)

    audit: AuditService = field(init=False)


__all__ = [
    "ALLOWED_SECRET_TYPES_BY_AUTH_MODE",
    "ApiError",
    "AuditService",
    "EmbeddingRequest",
    "MANAGED_EMBEDDINGS_PROVIDER_NAME",
    "MANAGED_RERANKER_PROVIDER_NAME",
    "MANAGED_SENTENCE_TRANSFORMERS_PROVIDER_TYPE",
    "MaskedProviderSecret",
    "ProviderAssignment",
    "ProviderAssignmentsRepository",
    "ProviderConfig",
    "ProviderConfigsRepository",
    "ProviderHealthCheck",
    "ProviderHealthChecksRepository",
    "ProviderManagementService",
    "ProviderManagementServiceAssignmentsMixin",
    "ProviderManagementServiceConfigurationsMixin",
    "ProviderManagementServiceDiscoveryAndHealthMixin",
    "ProviderModelCache",
    "ProviderModelCacheRepository",
    "ProviderModelInfo",
    "ProviderRegistry",
    "ProviderSecretCryptoError",
    "ProviderSecretService",
    "ProviderSelectionCandidate",
    "SQLAlchemyError",
    "SUPPORTED_PROVIDER_CATALOG",
    "SentenceTransformersEmbeddingProvider",
    "Session",
    "_sqlite_seed_lock",
    "_sqlite_seeding_tenants",
    "dataclass",
    "field",
    "get_settings",
    "logger",
    "logging",
    "text",
    "threading",
    "urlparse",
    "uuid",
    "validate_codex_desktop_settings",
]
