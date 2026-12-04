# Dependencies

## Runtime

| Dependency | Version range | Responsibility | Fallback / reason |
| --- | --- | --- | --- |
| `fastapi` | `>=0.115,<1` | HTTP routes, form parsing, JSON endpoints | The standard library HTTP server would add routing and validation work with no product benefit. |
| `uvicorn` | `>=0.30,<1` | Local ASGI server | `wsgiref` is not ASGI and would require a different app boundary. |
| `jinja2` | `>=3.1,<4` | Server-rendered workbench and partials | The product needs shared templates and auto-escaping; manual string assembly is not safe enough. |
| `python-multipart` | `>=0.0.9,<1` | Form uploads and URL-encoded forms | FastAPI form parsing requires it. |
| `cryptography` | `>=43,<47` | Fernet encryption for the user's API key | A hand-written cipher is not acceptable. The key file is outside SQLite. |
| `sqlalchemy` | `>=2,<3` | SQLAlchemy Core connections, transactions, and text SQL | Direct sqlite calls would make the migration and transaction boundary harder to test. |
| `alembic` | `>=1.13,<2` | Explicit schema migrations | The schema must be reproducible from an empty database in CI. |

## Development

| Dependency | Version range | Responsibility |
| --- | --- | --- |
| `pytest` | `>=8,<10` | Test runner and the product's fixed verification command |
| `ruff` | `>=0.17,<0.18` | Lint check in CI |
| `playwright` | `>=1.49,<2` | Real browser screenshots at 360, 390, 768, and 1280 CSS pixels |

## Not used

- No ORM: the domain is small and the database contract is explicit SQL, which keeps the migration and
  the patch-run state easy to inspect.
- No frontend framework: the workbench is server-rendered with small progressive enhancements.
- No code-execution library: verification is a single subprocess call to `pytest` in a copied workspace.
- No vector database or retrieval service: files are selected by the user and read directly.
- No telemetry or analytics package.

## Supply-chain notes

`uv.lock` pins the actual resolution. The package is installed from PyPI only; no Git dependency and no
third-party template is imported. The model endpoint is user-supplied and is not a package dependency.
