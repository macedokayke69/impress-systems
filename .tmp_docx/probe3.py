import json, urllib.request, urllib.error

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"


def call(url, headers=None, data=None, method=None):
    h = {"Accept": "application/json, text/plain, */*", "User-Agent": UA}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def gql(query):
    s, body = call("https://api.printables.com/graphql/",
                   {"Content-Type": "application/json", "Origin": "https://www.printables.com",
                    "Referer": "https://www.printables.com/"},
                   json.dumps({"query": query}).encode(), "POST")
    try:
        return json.loads(body)
    except Exception:
        return {"errors": [{"message": "non-json " + body[:120]}]}


def probe(label, expr):
    r = gql('{ searchPrints2(query:"bench", limit:1, offset:0){ items{ %s } } }' % expr)
    ok = "errors" not in r
    print(("OK  " if ok else "ERR ") + label, "=>", json.dumps(r.get("data", r.get("errors")))[:200])


print("=== Printables ===")
for label, expr in [
    ("user{id handle}", "user{id handle}"),
    ("user{id handle avatar}", "user{id handle avatar}"),
    ("image{file}", "image{file}"),
    ("image{hash}", "image{hash}"),
    ("image{name id}", "image{name id}"),
    ("image{id name alt}", "image{id name alt}"),
    ("image{width height}", "image{id name width height}"),
    ("image{order}", "image{id name order}"),
    ("image{filename}", "image{filename}"),
    ("previewFile", "previewFile{id name}"),
    ("stls", "stls{id name}"),
    ("filesCount only", "filesCount"),
    ("id name slug user", "id name slug user{id handle}"),
]:
    probe(label, expr)

print("\n=== MakerWorld search param discovery ===")
base = "https://makerworld.com/api/v1/search-service/select/design"
H = {"Referer": "https://makerworld.com/", "Origin": "https://makerworld.com"}
for qs in ["?q=bench&page=1&limit=3",
           "?keyword=bench",
           "?keyword=bench&page=0&limit=3",
           "?keyword=bench&offset=0&limit=3",
           "?search=bench&page=1&limit=3",
           "?keyword=bench&page=1&limit=3&type=design"]:
    s, b = call(base + qs, H)
    print(s, qs, b[:180])

for payload in [{"keyword": "bench", "page": 1, "limit": 3},
                {"q": "bench", "page": 1, "limit": 3},
                {"keyword": "bench", "page": 1, "limit": 3, "searchType": "design"}]:
    s, b = call(base, dict(H, **{"Content-Type": "application/json"}), json.dumps(payload).encode(), "POST")
    print("POST", s, json.dumps(payload), b[:180])
