import json, urllib.request, urllib.error

URL = "https://api.printables.com/graphql/"
HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/plain, */*",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Origin": "https://www.printables.com",
    "Referer": "https://www.printables.com/",
}


def gql(query):
    body = json.dumps({"query": query}).encode()
    req = urllib.request.Request(URL, data=body, headers=HEADERS, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return json.loads(raw)
        except Exception:
            print("   RAW", e.code, raw[:200])
            return {"errors": [{"message": raw[:200]}]}


CANDIDATES = [
    'searchPrints2(query:"bench", limit:1, offset:0){items{__typename id name}}',
    'searchPrints(query:"bench", limit:1){items{__typename id name}}',
    'searchPrints2(query:"bench", limit:1, offset:0, ordering:popular){items{__typename id name}}',
    'prints(query:"bench", limit:1){items{__typename id name}}',
]

root = None
for c in CANDIDATES:
    r = gql("{ " + c + " }")
    msg = json.dumps(r.get("errors", ""))[:220]
    print("TRY", c.split("(")[0], "->", ("OK" if "errors" not in r else msg))
    if "errors" not in r:
        root = c
        print(json.dumps(r)[:600])
        break

if root:
    typename = "PrintType"
    probe = {
        "id": "id", "name": "name", "slug": "slug", "uuid": "id",
        "filesCount": "filesCount", "likesCount": "likesCount",
        "downloadCount": "downloadCount", "ratingAvg": "ratingAvg",
        "datePublished": "datePublished", "tags": "tags{id name}",
        "license": "license{id name abbreviation}",
        "creator": "creator{id handle name}",
        "image": "image{id name fileId path url}",
        "category": "category{id name}",
    }
    for key, expr in probe.items():
        q = '{ searchPrints2(query:"bench", limit:1, offset:0){ items{ %s } } }' % expr
        r = gql(q)
        if "errors" not in r:
            print("\nFIELD OK:", key, "=>", json.dumps(r["data"])[:400])
        else:
            print("\nFIELD ERR:", key, "=>", json.dumps(r["errors"])[:300])
