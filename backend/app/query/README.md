# Query backend architecture

Query owns its API routers, schemas, models, repositories, services, and workers in this package.
The API router is registered from the application composition root in `app/main.py`.

Document ingestion and canonical document/chunk storage remain in the Documents and Ingestion
packages. Query uses those shared services to retrieve authorized evidence; it does not own a second
copy of document processing. Provider selection, authentication, database sessions, Redis client
construction, and process-wide metrics also remain shared infrastructure. Query-specific cache
behavior belongs in `services/cache_service.py` and uses the shared Redis client.

The frontend counterpart is `frontend/app/dashboard/query/`. Feature-owned answer components live in
that route's `_components/` directory, while the dashboard shell and Documents Hub remain in their
own application areas.
