import json, urllib.request, urllib.error

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"


def get(url):
    r = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": UA})
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")[:220]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:220]
    except Exception as e:
        return "FAIL", f"{type(e).__name__}: {e}"[:120]


bases = ["https://api.bambulab.com/v1", "https://api.bambulab.com"]
paths = [
    "/search-service/select/design?keyword=bench&page=1&limit=2",
    "/search-service/select/design?q=bench&page=1&limit=2",
    "/search-service/suggest?keyword=bench",
    "/design-service/design/1717122?handle=en",
]
for base in bases:
    for path in paths:
        url = base + path
        status, body = get(url)
        print(f"{status} {url}\n     {body[:180]}")

print("\n=== makerworld design detail: what print profile data exists? ===")
status, body = get("https://api.bambulab.com/v1/design-service/design/1717122")
print(status)
try:
    d = json.loads(body)
    print("keys:", list(d)[:20])
except Exception:
    pass
