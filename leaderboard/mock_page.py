"""Build a local copy of the leaderboard page with a mock claude.ai runtime, to test it outside claude.ai.

py leaderboard/mock_page.py leaderboard/leaderboard.html leaderboard/rows.json mock.html
  py -m http.server 8799 --bind 127.0.0.1      # then open http://127.0.0.1:8799/mock.html#outsider

The page talks to claude.ai through window.claude.use("db") and window.claude.use("user"). The mock stands in
for both, and the URL hash picks which kind of visitor is looking:
  #outsider     signed in, opened the public link, not invited: db answers (read-only), user is absent
  #signedout    not signed in: neither answers
  #contributor  invited with write access: both answer, writes succeed
  #viewer       invited without write access: both answer, writes are refused
rows.json is {"official": [...], "entries": [...]}: the rows the mock database holds.
"""
import json
import sys
from pathlib import Path

MOCK = """<script>
(() => {
  const mode = location.hash.slice(1) || "outsider";
  const data = __ROWS__;
  const store = {};                       // entries/<id> -> {runs: [...]}
  if (data.entries.length) store["entries/seed"] = {runs: data.entries};
  const listeners = [];
  const snap = name => ({docs: (name === "official" ? data.official : Object.values(store)).map(d => ({data: () => d}))});
  const db = {
    collection: name => ({onSnapshot: ok => { listeners.push([name, ok]); setTimeout(() => ok(snap(name)), 0); }}),
    doc: path => ({
      get: async () => ({exists: path in store, data: () => store[path]}),
      set: async v => {
        if (mode !== "contributor") { const e = new Error("write refused"); e.code = "permission_denied"; throw e; }
        store[path] = v;
        listeners.forEach(([name, ok]) => ok(snap(name)));
      }})
  };
  const user = {id: async () => "mock-user"};
  window.claude = {use: async name => mode === "signedout" ? null
    : name === "db" ? db : name === "user" ? (mode === "outsider" ? null : user) : null};
})();
</script>
"""


def main():
    src, rows, out = (Path(a) for a in sys.argv[1:4])
    html = src.read_text(encoding="utf-8")
    marker = "<script>\nconst TYPES"
    if html.count(marker) != 1:
        raise SystemExit("could not find the page's script to put the mock in front of")
    mock = MOCK.replace("__ROWS__", json.dumps(json.loads(rows.read_text(encoding="utf-8"))).replace("<", "\\u003c"))
    out.write_text(html.replace(marker, mock + marker), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
