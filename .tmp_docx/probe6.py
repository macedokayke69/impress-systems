import json, urllib.request, urllib.error

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
H = {"Accept": "application/json", "User-Agent": UA, "Referer": "https://makerworld.com/", "Origin": "https://makerworld.com"}


def get(url):
    req = urllib.request.Request(url, headers=H)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"_http": e.code, "_body": e.read().decode()[:100]}
    except Exception as e:
        return {"_err": type(e).__name__}


def summarize(d):
    if "_http" in d or "_err" in d:
        return f"ERR {d}"
    hits = d.get("hits") or []
    first = hits[0].get("title") if hits else "-"
    return f"total={d.get('total')} n={len(hits)} first={first[:40]!r}"


base = "https://makerworld.com/api/v1/search-service/select/design"
print("=== same endpoint, different query params ===")
for param in ["q", "keyword", "search", "query", "name", "title", "word", "k", "kw", "text"]:
    a = get(f"{base}?{param}=bench&page=1&limit=2")
    b = get(f"{base}?{param}=vase&page=1&limit=2")
    same = summarize(a).split("first=")[-1] == summarize(b).split("first=")[-1]
    print(f"{param:9} bench: {summarize(a):55} | vase: {summarize(b):55} {'SAME!' if same else 'differs'}")

print("\n=== sibling paths with q= ===")
for path in ["search-service/search", "search-service/select/model", "search-service/select/all",
             "search-service/suggest", "search-service/select/design-v2", "design-service/search"]:
    d = get(f"https://makerworld.com/api/v1/{path}?q=bench&page=1&limit=2")
    print(f"{path:35} {summarize(d)}")

print("\n=== does paging work on the design endpoint? ===")
for page in [1, 2, 3]:
    d = get(f"{base}?q=bench&page={page}&limit=2")
    hits = d.get("hits") or []
    print(page, [h.get("title", "")[:26] for h in hits])
