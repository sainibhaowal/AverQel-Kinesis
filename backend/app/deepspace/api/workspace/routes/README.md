# DeepSpace Workspace API (`app/deepspace/api/workspace/routes`)

Decomposes the former 2,065-line `workspace.py` into focused modules under the shared `APIRouter(prefix="/deepspace/chats")`:
`__init__.py` (façade), `shared.py`, `core_routes.py`, `extended_routes.py`.
