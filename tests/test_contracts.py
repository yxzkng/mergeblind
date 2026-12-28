import unittest
from collections import defaultdict

from mergeblind.engine import compare
from mergeblind.extract import extract


def index(**files):
    data = defaultdict(list)
    for path, source in files.items():
        for f in extract(path, source):
            data[f.kind, f.key].append((path, f))
    return data


class Contracts(unittest.TestCase):
    def test_spring_fetch(self):
        service = '@RequestMapping("/api")\n@GetMapping("/{id}")'
        caller = 'fetch(\x60/api/\x24{user.id}?x=1\x60)'
        both = index(**{"Server.java": service, "web.ts": caller})
        client = index(**{"web.ts": caller})
        issue, = compare("new", "old", {}, both, client)
        self.assertEqual(issue["key"], "GET /api/{}")
        self.assertEqual(issue["evidence"][1]["line"], 2)
        self.assertFalse(list(compare("a", "b", both, client, client)))
        self.assertFalse(list(compare("a", "b", both, {}, both)))

    def test_fastapi(self):
        code = 'r = APIRouter(prefix="/v1")\n@r.post("/pay")\nasync def pay(): pass'
        fact, = (f for f in extract("api.py", code) if f.kind == "route")
        self.assertEqual(fact.key, "POST /v1/pay")
        self.assertEqual(fact.line, 2)

    def test_js(self):
        source = """
        // fetch("/obsolete")
        app.get("/users/:id", handler)
        axios.get("/users/{id}")
        fetch("/users", {method: "post"})
        fetch("/users", opts)
        fetch("https://other.example")
        """
        self.assertEqual([(f.kind, f.key) for f in extract("app.js", source)], [
            ("route", "GET /users/{}"), ("request", "GET /users/{}"),
            ("request", "POST /users")])

    def test_flyway_identity(self):
        a, b = {"db/V003_0__one.sql": ""}, {"db/V3__two.sql": ""}
        merged = index(**a, **b)
        item, = compare("a", "b", index(**a), index(**b), merged)
        self.assertEqual(item["key"], "db / V3")
        self.assertFalse(list(compare("a", "b", index(**a), merged, merged)))

    def test_migration_folders_are_scoped(self):
        a, b = {"db/V2__a.sql": ""}, {"other/V2__b.sql": ""}
        self.assertFalse(list(compare("a", "b", index(**a), index(**b), index(**a, **b))))

    def test_alembic(self):
        a = {"versions/a.py": 'revision: str = "a"\ndown_revision = "base"'}
        b = {"versions/b.py": 'revision = "b"\ndown_revision = "base"'}
        item, = compare("a", "b", index(**a), index(**b), index(**a, **b))
        self.assertEqual(item["rule"], "alembic-fork")
