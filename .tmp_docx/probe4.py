import json, urllib.request, urllib.error

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"


def head(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.headers.get("Content-Type"), len(r.read(64))
    except urllib.error.HTTPError as e:
        return e.code, None, 0
    except Exception as e:
        return "FAIL", type(e).__name__, 0


print("=== MakerWorld first hit (full) ===")
req = urllib.request.Request("https://makerworld.com/api/v1/search-service/select/design?q=bench&page=1&limit=1",
                             headers={"Accept": "application/json", "User-Agent": UA,
                                      "Referer": "https://makerworld.com/", "Origin": "https://makerworld.com"})
with urllib.request.urlopen(req, timeout=25) as r:
    data = json.loads(r.read().decode())
print("total:", data.get("total"))
print("keys:", list(data.keys()))
hit = (data.get("hits") or [{}])[0]
print(json.dumps(hit, indent=1, ensure_ascii=False)[:1500])

print("\n=== Printables image URL patterns (print 281912, image 1223275) ===")
pid, iid, name = "281912", "1223275", "yellow_3_jaw.jpg"
patterns = [
    f"https://media.printables.com/media/prints/{pid}/{iid}_{name}",
    f"https://media.printables.com/media/prints/{pid}/images/{iid}_{name}",
    f"https://media.printables.com/media/prints/{pid}/{iid}/{name}",
    f"https://media.printables.com/media/prints/{pid}_images/{iid}_{name}",
    f"https://api.printables.com/api/files/{iid}/thumbnail",
    f"https://media.printables.com/media/prints/{iid}/{name}",
]
for p in patterns:
    print(head(p), p)
