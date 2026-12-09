#!/usr/bin/env python3
"""Скачать посты стены VK до даты включительно + фото.
Запуск: python3 vk_dump.py <access_token> [domain] [YYYY-MM-DD]
Только stdlib. Результат: ./out/posts.json, ./out/posts.csv, ./out/photos/
"""
import csv, json, os, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

MSK = timezone(timedelta(hours=3))
TOKEN = sys.argv[1]
DOMAIN = sys.argv[2] if len(sys.argv) > 2 else "priwetvsem"
DAY = sys.argv[3] if len(sys.argv) > 3 else "2024-03-20"
# включительно: всё до конца дня по Москве
CUTOFF = int((datetime.fromisoformat(DAY).replace(tzinfo=MSK) + timedelta(days=1)).timestamp())
OUT = "out"


def api(method, **params):
    params |= {"access_token": TOKEN, "v": "5.199"}
    for attempt in range(8):
        data = urllib.parse.urlencode(params).encode()
        with urllib.request.urlopen(f"https://api.vk.com/method/{method}", data, timeout=30) as r:
            resp = json.load(r)
        if "error" in resp:
            if resp["error"]["error_code"] in (6, 9):  # too many requests / flood control
                wait = 30 * 2 ** attempt
                print(f"\nVK: {resp['error']['error_msg']}, жду {wait} c")
                time.sleep(wait)
                continue
            sys.exit(f"VK error: {resp['error']['error_msg']}")
        return resp["response"]
    sys.exit("VK: rate limit не отпускает")


def biggest(photo):
    if photo.get("orig_photo"):
        return photo["orig_photo"]["url"]
    return max(photo["sizes"], key=lambda s: s.get("width", 0) * s.get("height", 0))["url"]


def photos_of(post):
    atts = list(post.get("attachments", []))
    for rep in post.get("copy_history", []):  # фото из репостов тоже
        atts += rep.get("attachments", [])
    return [biggest(a["photo"]) for a in atts if a["type"] == "photo"]


def main():
    os.makedirs(f"{OUT}/photos", exist_ok=True)
    os.makedirs(f"{OUT}/pages", exist_ok=True)
    # стена идёт от новых к старым: двоичным поиском находим первый offset с датой < CUTOFF (offset 0 = закреп, пропускаем)
    first = api("wall.get", domain=DOMAIN, count=1)
    total = first["count"]
    pinned = [p for p in first["items"] if p["date"] < CUTOFF]  # старый закреп стоит на offset 0, поиск его не увидит
    lo, hi = 1, total
    start_file = f"{OUT}/start_offset.txt"  # чтобы перезапуск не тратил лимит на повторный поиск
    if os.path.exists(start_file):
        with open(start_file) as f:
            lo = hi = int(f.read())
    while lo < hi:
        mid = (lo + hi) // 2
        time.sleep(1.5)
        if api("wall.get", domain=DOMAIN, count=1, offset=mid)["items"][0]["date"] < CUTOFF:
            hi = mid
        else:
            lo = mid + 1
    with open(start_file, "w") as f:
        f.write(str(lo))
    print(f"Посты до {DAY} начинаются с offset {lo} из {total}")
    offset = lo
    while offset < total:
        page = f"{OUT}/pages/{offset:06d}.json"  # кэш: перезапуск продолжает с места
        if os.path.exists(page):
            with open(page, encoding="utf-8") as f:
                r = json.load(f)
        else:
            r = api("wall.get", domain=DOMAIN, count=100, offset=offset)
            with open(page, "w", encoding="utf-8") as f:
                json.dump(r, f, ensure_ascii=False)
            time.sleep(1.5)
        offset += 100
        print(f"{min(offset, total)}/{total}")
    posts = pinned
    for name in sorted(os.listdir(f"{OUT}/pages")):
        with open(f"{OUT}/pages/{name}", encoding="utf-8") as f:
            posts += json.load(f)["items"]
    # shortcut: кэш по offset; если на стене появятся новые посты между запусками — удалить out/pages
    uniq = {p["id"]: p for p in posts}
    keep = sorted((p for p in uniq.values() if p["date"] < CUTOFF), key=lambda p: p["date"])
    print(f"Всего постов: {total}, до {DAY} включительно: {len(keep)}")

    def fetch_photo(job):  # 16 потоков; файлы, которые не скачались, ниже попробует ещё раз цикл CSV
        url, path = job
        try:
            urllib.request.urlretrieve(url, path + ".part")
            os.replace(path + ".part", path)
        except Exception:
            pass
    jobs = [(url, f"{OUT}/photos/{p['id']}_{i}.jpg") for p in keep for i, url in enumerate(photos_of(p), 1)]
    with ThreadPoolExecutor(16) as ex:
        list(ex.map(fetch_photo, [j for j in jobs if not os.path.exists(j[1])]))

    with open(f"{OUT}/posts.json", "w", encoding="utf-8") as f:
        json.dump(keep, f, ensure_ascii=False, indent=1)

    with open(f"{OUT}/posts.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "date_msk", "text", "likes", "reposts", "comments", "views", "url", "attachments", "photo_files"])
        for p in keep:
            files = []
            for i, url in enumerate(photos_of(p), 1):
                name = f"{p['id']}_{i}.jpg"
                path = f"{OUT}/photos/{name}"
                if not os.path.exists(path):
                    try:
                        urllib.request.urlretrieve(url, path)
                    except Exception as e:
                        print(f"фото {name} не скачалось: {e}")
                        continue
                files.append(name)
            atts = [a["type"] for a in p.get("attachments", [])] + (["repost"] if p.get("copy_history") else [])
            w.writerow([
                p["id"],
                datetime.fromtimestamp(p["date"], MSK).strftime("%Y-%m-%d %H:%M"),
                p.get("text", "") or "".join(r.get("text", "") for r in p.get("copy_history", [])),
                p.get("likes", {}).get("count", 0),
                p.get("reposts", {}).get("count", 0),
                p.get("comments", {}).get("count", 0),
                p.get("views", {}).get("count", ""),
                f"https://vk.com/wall{p['owner_id']}_{p['id']}",
                ",".join(atts),
                " ".join(files),
            ])
    print(f"Готово: {os.path.abspath(OUT)}")


assert datetime.fromtimestamp(CUTOFF - 1, MSK).strftime("%Y-%m-%d %H:%M:%S") == f"{DAY} 23:59:59"

if __name__ == "__main__":
    main()
