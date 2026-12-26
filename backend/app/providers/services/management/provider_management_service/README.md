# Provider Management Service (`app/providers/services/management/provider_management_service`)

Decomposes the former 2,237-line `ProviderManagementService` into 3 cohesive mixins behind the `__init__.py` façade:
`shared.py`, `configurations.py`, `assignments.py`, `discovery_and_health.py`.
