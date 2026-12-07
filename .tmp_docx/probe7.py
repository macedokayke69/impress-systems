import json, urllib.request, urllib.error, http.cookiejar

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def req(url, payload=None, extra_headers=None):
    headers = {"Accept": "application/json", "User-Agent": UA,
               "Referer": "https://makerworld.com/", "Origin": "https://makerworld.com"}
    headers.update(extra_headers or {})
    body = json.dumps(payload).encode() if payload is not None else None
    if body:
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=body, headers=headers, method="POST" if body else "GET")
    try:
        with opener.open(r, timeout=20) as resp:
            return resp.status, resp.read().decode()[:300]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:300]
    except Exception as e:
        return "FAIL", f"{type(e).__name__}: {e}"


def cookies():
    return {c.name: c.value for c in jar}


print("1) cookiejar before:", cookies())

print("\n2) GET design detail (anon) ->", req("https://makerworld.com/api/v1/design-service/design/1717122?handle=en"))
print("   cookies now:", list(cookies()))

print("\n3) POST suggest with keyword, no csrf header ->", req(
    "https://makerworld.com/api/v1/search-service/suggest", {"keyword": "bench"}))

print("\n4) POST suggest with keyword + X-CSRF-Token from cookie ->")
csrf = cookies().get("csrf_token") or cookies().get("__csrf") or ""
print("   csrf cookie value:", csrf[:20] or "(none)")
print("   ", req("https://makerworld.com/api/v1/search-service/suggest", {"keyword": "bench"},
              {"X-CSRF-Token": csrf} if csrf else {}))

print("\n5) POST select/design with keyword ->")
print("   ", req("https://makerworld.com/api/v1/search-service/select/design",
                {"keyword": "bench", "page": 1, "limit": 3}))

print("\n6) POST select/design with keyword + csrf header ->")
print("   ", req("https://makerworld.com/api/v1/search-service/select/design",
                {"keyword": "bench", "page": 1, "limit": 3},
                {"X-CSRF-Token": csrf} if csrf else {}))

print("\n7) try GET homepage to seed cookies ->", req("https://makerworld.com/en"))
print("   cookies now:", list(cookies()))
