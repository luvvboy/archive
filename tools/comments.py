# Комментарии (вместе с ответами) к уже скачанным постам из out/pages.
# Запуск: python3 comments.py <access_token>. Кэш: out/comments/<post_id>.json, итог: out/comments.csv
import csv, json, os, sys, time
sys.path.insert(0, os.getcwd())
import vk_dump as v


def fetch_all(owner, post, **extra):
    """Все страницы wall.getComments; extended=1 даёт имена авторов."""
    items, profiles, groups, offset = [], [], [], 0
    while True:
        r = v.api("wall.getComments", owner_id=owner, post_id=post, count=100, offset=offset,
                  extended=1, need_likes=1, thread_items_count=10, sort="asc", **extra)
        items += r["items"]; profiles += r.get("profiles", []); groups += r.get("groups", [])
        offset += 100
        time.sleep(0.4)
        if offset >= r.get("current_level_count", r["count"]):
            return items, profiles, groups


def post_comments(p):
    items, profiles, groups = fetch_all(p["owner_id"], p["id"])
    for c in items:  # в ответе только первые 10 ответов ветки — дотягиваем остальные
        th = c.get("thread", {})
        if th.get("count", 0) > len(th.get("items", [])):
            th["items"], pr, gr = fetch_all(p["owner_id"], p["id"], comment_id=c["id"])
            profiles += pr; groups += gr
    return {"items": items, "profiles": profiles, "groups": groups}


BATCH = """var ids = %s; var res = []; var i = 0;
while (i < ids.length) {
  res.push(API.wall.getComments({"owner_id": %d, "post_id": ids[i], "count": 100, "extended": 1,
    "need_likes": 1, "thread_items_count": 10, "sort": "asc"}));
  i = i + 1;
}
return res;"""


def prefetch(posts):
    """execute: 25 постов за запрос. Кэширует только полные ответы; длинные ветки и ошибки дотянет post_comments."""
    todo = [p for p in posts if not os.path.exists(f"{v.OUT}/comments/{p['id']}.json")]
    for k in range(0, len(todo), 25):
        chunk = todo[k:k + 25]
        res = v.api("execute", code=BATCH % (json.dumps([p["id"] for p in chunk]), chunk[0]["owner_id"]))
        for p, r in zip(chunk, res):
            if not r or r.get("current_level_count", r["count"]) > 100 or any(
                    c.get("thread", {}).get("count", 0) > len(c.get("thread", {}).get("items", [])) for c in r["items"]):
                continue
            with open(f"{v.OUT}/comments/{p['id']}.json", "w", encoding="utf-8") as f:
                json.dump({"items": r["items"], "profiles": r.get("profiles", []), "groups": r.get("groups", [])}, f, ensure_ascii=False)
        print(f"batch {min(k + 25, len(todo))}/{len(todo)}")
        time.sleep(0.4)


def main():
    os.makedirs(f"{v.OUT}/comments", exist_ok=True)
    posts = []
    for name in sorted(os.listdir(f"{v.OUT}/pages")):
        with open(f"{v.OUT}/pages/{name}", encoding="utf-8") as f:
            posts += [p for p in json.load(f)["items"] if p["date"] < v.CUTOFF and p.get("comments", {}).get("count")]
    print(f"Постов с комментариями: {len(posts)}")
    assert len({p["owner_id"] for p in posts}) <= 1  # BATCH подставляет один owner_id на пачку
    prefetch(posts)
    rows = []
    for k, p in enumerate(posts, 1):
        path = f"{v.OUT}/comments/{p['id']}.json"
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        else:
            data = post_comments(p)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            print(f"{k}/{len(posts)}")
        names = {u["id"]: f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() for u in data["profiles"]}
        names |= {-g["id"]: g["name"] for g in data["groups"]}
        for c in data["items"]:
            for x in [c] + c.get("thread", {}).get("items", []):
                rows.append([p["id"], x["id"], "" if x is c else c["id"],
                             v.datetime.fromtimestamp(x["date"], v.MSK).strftime("%Y-%m-%d %H:%M"),
                             names.get(x.get("from_id"), x.get("from_id", "")), x.get("text", ""),
                             x.get("likes", {}).get("count", 0)])
    with open(f"{v.OUT}/comments.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["post_id", "comment_id", "reply_to", "date_msk", "author", "text", "likes"])
        w.writerows(rows)
    print(f"Готово: {len(rows)} комментариев")


if __name__ == "__main__":
    main()
