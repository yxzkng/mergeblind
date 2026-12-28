import unittest

from mergeblind.extract import extract


class Syntax(unittest.TestCase):
    def keys(self, src, path="web.ts"):
        return [fact.key for fact in extract(path, src) if fact.kind in {"route", "request"}]

    def test_ignore_examples_and_comments(self):
        source = r'''
          const sample = "fetch('/example')";
          const doc = `axios.get("/example")`;
          const quoted = 'don\'t fetch("/example")';
          /* multiple
             fetch('/example') */
          other.fetch('/example'); // fetch('/example')
          const re = /fetch("\/example")/;
          fetch(/* on purpose */ "/real");
        '''
        self.assertEqual(self.keys(source), ["GET /real"])

    def test_nested_method_and_headers(self):
        source = '''
          fetch("/orders", {headers: {method: "delete"}})
          fetch(
            "/pay",
            {headers: {token: fn(a, b)}, "method": "post", body: JSON.stringify({x: 2})},
          )
          fetch("/ping", { signal })
          router.get("/users/:id", async ctx => {
            return axios.get(`/profile/\x24{ctx.id}`)
          })
        '''
        self.assertEqual(self.keys(source, "web.mjs"), [
            "GET /orders", "POST /pay", "GET /ping", "GET /users/{}", "GET /profile/{}"])

    def test_nonliteral_methods_are_not_guessed(self):
        source = '''
          fetch("/a", {method})
          fetch("/b", {method: variable})
          fetch("/c", {method: "POST", ...overrides})
          fetch("/d", { ...defaults, method: "PUT" })
          fetch("/e" + path)
          fetch("/f", opts)
        '''
        self.assertEqual(self.keys(source), ["PUT /d"])

    def test_spring_scopes_and_arrays(self):
        source = '''
          @RequestMapping(
              path = "/api"
          )
          class A {
              @GetMapping(produces="application/json") public String get() {}
              @PostMapping(value = {"/one", "/two"}) public String post() {}
              @RequestMapping(value="/bye", method=RequestMethod.DELETE) void bye() {}
              // @GetMapping("/bad")
          }
          class B { @GetMapping("/home") String get() {} }
        '''
        self.assertEqual(self.keys(source, "Test.java"),
                         ["GET /api", "POST /api/one", "POST /api/two", "DELETE /api/bye", "GET /home"])

    def test_spring_dynamic_prefix_and_kotlin(self):
        source = '''
          @RequestMapping(PREFIX) class A { @GetMapping("/not-root") fun get() {} }
          @RequestMapping("/items") class B {
              @GetMapping() fun list() {}
              @PatchMapping(path = ["/{id}"]) fun patch() {}
          }
        '''
        self.assertEqual(self.keys(source, "Test.kt"), ["GET /items", "PATCH /items/{}"])

    def test_fastapi_keyword_path(self):
        self.assertEqual(self.keys('@app.get(path="/a")\ndef a(): pass', "app.py"), ["GET /a"])

    def test_unbalanced_call_is_not_a_fact(self):
        with self.assertRaises(SyntaxError):
            self.keys('fetch("/bad", {headers: {})')

    def test_browser_fetch_and_generic_axios(self):
        source = """
        window.fetch('/one')
        globalThis.fetch('/two', {method: 'post'})
        cache.fetch('/not-http')
        axios.get<Page<Row[]>>('/orders')
        app.get('/setting')
        """
        self.assertEqual(self.keys(source), ["GET /one", "POST /two", "GET /orders"])
