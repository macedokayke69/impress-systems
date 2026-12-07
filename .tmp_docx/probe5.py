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
    except Exception as e:
        return "FAIL", type(e).__name__


def gql(query):
    s, body = call("https://api.printables.com/graphql/",
                   {"Content-Type": "application/json", "Origin": "https://www.printables.com",
                    "Referer": "https://www.printables.com/"},
                   json.dumps({"query": query}).encode(), "POST")
    try:
        return json.loads(body)
    except Exception:
        return {"errors": [{"message": "non-json"}]}


def probe(label, expr):
    r = gql('{ searchPrints2(query:"bench", limit:1, offset:0){ items{ %s } } }' % expr)
    ok = "errors" not in r
    print(("OK  " if ok else "ERR ") + label, "=>", json.dumps(r.get("data", r.get("errors")))[:240])


print("=== more PrintType / image fields ===")
for label, expr in [
    ("images", "images{id name}"),
    ("thumbnail", "thumbnail"),
    ("imageUrl", "imageUrl"),
    ("previewImage", "previewImage{id name}"),
    ("image{id name imageUrl}", "image{id name imageUrl}"),
    ("image{id name urlThumb}", "image{id name urlThumb}"),
    ("printSettings", "__typename"),
    ("id name image user", 'id name slug image{id name} user{id handle}'),
]:
    probe(label, expr)

print("\n=== REST guesses ===")
for url in ["https://api.printables.com/api/print/281912",
            "https://api.printables.com/api/v1/prints/281912",
            "https://api.printables.com/api/files/281912",
            "https://www.printables.com/api/v1/prints/281912"]:
    s, b = call(url)
    print(s, url, str(b)[:160])
