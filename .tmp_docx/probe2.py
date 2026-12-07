import json, urllib.request, urllib.error

PURL = "https://api.printables.com/graphql/"
PHEAD = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/plain, */*",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Origin": "https://www.printables.com",
    "Referer": "https://www.printables.com/",
}


def gql(query):
    req = urllib.request.Request(PURL, data=json.dumps({"query": query}).encode(), headers=PHEAD, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {"errors": [{"message": "non-json"}]}


def probe(label, expr):
    q = '{ searchPrints2(query:"bench", limit:1, offset:0){ items{ %s } } }' % expr
    r = gql(q)
    ok = "errors" not in r
    print(("OK  " if ok else "ERR ") + label, "=>", json.dumps(r.get("data", r.get("errors")))[:220])


for label, expr in [
    ("image.id+name", "image{id name}"),
    ("image.createdAt", "image{createdAt}"),
    ("image all-ish", "image{id name}"),
    ("author", "author{id handle name}"),
    ("user", "user{id handle name}"),
    ("profile", "profile{id handle name}"),
    ("summary", "summary"),
    ("description", "description"),
    ("files", "files{id name}"),
    ("files.downloadUrl", "files{id name downloadUrl}"),
    ("files.stl", "files{id name stlPath}"),
    ("ordering arg", 'ordering:"-likes"'),
    ("categoryId arg", "categoryId:49"),
]:
    probe(label, expr)

print("\n--- args of searchPrints2 ---")
for args in ['query:"bench", limit:1, offset:0, ordering:"-likes"',
             'query:"bench", limit:1, offset:0, ordering:"likes"',
             'query:"bench", first:1',
             'query:"bench"']:
    q = "{ searchPrints2(%s){ items{ id } } }" % args
    r = gql(q)
    print(("OK  " if "errors" not in r else "ERR ") + args, "=>", json.dumps(r.get("data", r.get("errors")))[:200])

print("\n--- MakerWorld search guesses ---")
MWHEAD = {
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://makerworld.com/",
    "Origin": "https://makerworld.com",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
}
for url in [
    "https://makerworld.com/api/v1/search-service/select/design?keyword=bench&page=1&limit=5",
    "https://makerworld.com/api/v1/design-service/search?keyword=bench&page=1",
]:
    try:
        req = urllib.request.Request(url, headers=MWHEAD)
        with urllib.request.urlopen(req, timeout=20) as r:
            print(r.status, url, r.read().decode()[:200])
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, url, e.read().decode()[:120])
    except Exception as e:
        print("FAIL", url, type(e).__name__, str(e)[:120])
