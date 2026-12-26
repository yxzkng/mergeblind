"""Generate a real, disposable Git history for the one-command demo."""
import tempfile
from pathlib import Path

from .engine import scan
from .repo import git, resolve


def demo():
    with tempfile.TemporaryDirectory(prefix="mergeblind-demo-") as tmp:
        root = Path(tmp)

        def commit(files):
            for name, data in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(data, encoding="utf-8")
            git(root, "add", ".")
            git(root, "commit", "-qm", "Add " + ", ".join(files))

        git(root, "init", "-b", "main", "--template=")
        git(root, "config", "user.name", "MergeBlind Demo")
        git(root, "config", "user.email", "demo@example.org")
        handler = 'from fastapi import FastAPI\napp = FastAPI()\n\n@app.get("/v1/orders/{id}")\ndef order(id: str):\n    return {"id": id}\n'
        commit({"api/orders.py": handler})
        branches = {
            "api-v2": {"api/orders.py": handler.replace("/v1/", "/v2/"),
                       "db/V42__orders.sql": "CREATE TABLE orders (id int);\n"},
            "mobile": {"web/order.ts": 'export function receipt(id: string) {\n'
                                       '  return fetch(\x60/v1/orders/\x24{id}\x60)\n}\n'},
            "ledger": {"db/V42__ledger.sql": "CREATE TABLE ledger (id int);\n"},
            "route-fix": {"api/orders.py": handler.replace("{id}", "{order_id}")
                          .replace("order(id:", "order(order_id:").replace('": id}', '": order_id}')},
        }
        refs = {}
        for name, files in branches.items():
            git(root, "switch", "-qc", name, "main")
            commit(files)
            refs[name] = resolve(root, "HEAD")
        return scan(root, refs)
