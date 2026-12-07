import json, re, urllib.request, urllib.error

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"


def fetch(url, payload=None):
    headers = {"Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
               "User-Agent": UA, "Referer": "https://makerworld.com/",
               "Origin": "https://makerworld.com"}
    body = json.dumps(payload).encode() if payload else None
    if body:
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=body, headers=headers, method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(r, timeout=25) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")


status, headers, html = fetch("https://makerworld.com/en")
print("homepage:", status, "len:", len(html))
print("set-cookie:", headers.get("Set-Cookie"))
print("server:", headers.get("Server"), "| cf-ray:", headers.get("cf-ray"))

for name in ["csrf", "csrftoken", "x-csrf", "csrfToken", "_csrf", "token"]:
    hits = [m.start() for m in re.finditer(name, html, re.I)][:3]
    if hits:
        for h in hits:
            print(f"  {name!r} @ {h}: ...{html[max(0,h-90):h+110]}...".replace("\n", " "))
        print()

print("\n--- try API with common csrf header spellings ---")
for header in ["X-CSRFToken", "X-CSRF-Token", "X-XSRF-TOKEN", "csrf-token"]:
    s, h, body = fetch("https://makerworld.com/api/v1/search-service/select/design",
                       {"keyword": "bench", "page": 1, "limit": 2})
    print(header, "->", s, body[:80])
    break

print("\n--- GET variant of search-service/suggest with keyword ---")
s, h, body = fetch("https://makerworld.com/api/v1/search-service/suggest?keyword=bench")
print(s, body[:300])
