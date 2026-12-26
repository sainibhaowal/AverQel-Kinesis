# DeepSpace Library API (`app/deepspace/api/workspace/library`)

Decomposes the former 2,928-line `library.py` into 5 focused modules under the shared `APIRouter(prefix="/deepspace/library")`:
`__init__.py` (façade), `shared.py` (helpers/serializers), `uploads.py`, `folders_and_listing.py`, `files_and_assets.py`, `datasets_and_archives.py`.
