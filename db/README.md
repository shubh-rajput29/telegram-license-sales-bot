# Database

`schema.sql` is a schema-only SQLite bootstrap file for local development. It contains table definitions, indexes, and triggers, but no production data.

## Create A Local Database

From the project root:

```bash
python3 - <<'PY'
import sqlite3
from pathlib import Path

conn = sqlite3.connect('db/database.db')
conn.executescript(Path('db/schema.sql').read_text())
conn.close()
print('created db/database.db')
PY
```

`./bot start` runs the same bootstrap automatically when `db/database.db` is missing.

## Validate The Schema

```bash
python3 -c "import sqlite3, pathlib, tempfile; p=tempfile.NamedTemporaryFile(delete=True); conn=sqlite3.connect(p.name); conn.executescript(pathlib.Path('db/schema.sql').read_text()); conn.close(); print('schema ok')"
```

## Production Policy

Do not commit production database files:

- `db/database.db`
- `*.db`
- `*.db-wal`
- `*.db-shm`
- `*.sqlite`
- `*.sqlite3`

Use `schema.sql` for public source control and keep real order/user/payment data on the deployment machine or in private backups.
