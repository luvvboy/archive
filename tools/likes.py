# Кто лайкнул и кто репостнул (публично) каждый пост из out/posts.json.
# Запуск: python3 likes.py <access_token>. Кэш: out/likes/<post_id>.json, имена: out/people.json
import json, os, sys, time
sys.path.insert(0, os.getcwd())
import vk_dump as v

BATCH = """var ids = %s; var res = []; var i = 0;
while (i < ids.length) {
  res.push([API.likes.getList({"type": "post", "owner_id": %d, "item_id": ids[i], "count": 1000}),
            API.likes.getList({"type": "post", "owner_id": %d, "item_id": ids[i], "count": 1000, "filter": "copies"})]);
  i = i + 1;
}
return res;"""


def all_ids(p, flt):
    """Дотягивает список больше 1000 постранично (редкий случай)."""
    out, offset = [], 0
    while True:
        r = v.api("likes.getList", type="post", owner_id=p["owner_id"], item_id=p["id"], count=1000, offset=offset, filter=flt)
        out += r["items"]
        offset += 1000
        time.sleep(0.4)
        if len(r["items"]) < 1000:  # счётчик VK бывает меньше реального списка — идём до неполной страницы
            return out


def main():
    os.makedirs(f"{v.OUT}/likes", exist_ok=True)
    posts = json.load(open(f"{v.OUT}/posts.json", encoding="utf-8"))
    todo = [p for p in posts if not os.path.exists(f"{v.OUT}/likes/{p['id']}.json")]
    w, n = int(os.environ.get("WORKER", 0)), int(os.environ.get("WORKERS", 1))
    todo = [] if os.environ.get("NAMES_ONLY") else todo[w::n]
    if os.environ.get("FIX_BIG"):  # перекачать посты, где список упёрся в 1000 (старая версия обрезала)
        done_log = f"{v.OUT}/likes_fixed.txt"  # уже исправленные — чтобы перезапуск продолжал с места
        done = set(open(done_log).read().split()) if os.path.exists(done_log) else set()
        for p in posts:
            path = f"{v.OUT}/likes/{p['id']}.json"
            d = json.load(open(path)) if os.path.exists(path) and str(p["id"]) not in done else None
            if d and (len(d["likes"]) >= 1000 or len(d["copies"]) >= 1000):
                d = {"likes": all_ids(p, "likes") if len(d["likes"]) >= 1000 else d["likes"],
                     "copies": all_ids(p, "copies") if len(d["copies"]) >= 1000 else d["copies"]}
                json.dump(d, open(path, "w"))
                open(done_log, "a").write(f"{p['id']}\n")
                print("fixed", p["id"], len(d["likes"]))
        todo = []  # NAMES_ONLY: только собрать имена  # параллельные процессы берут разные посты; VK разрешает ~3 запроса/с на токен
    owner = posts[0]["owner_id"]
    assert all(p["owner_id"] == owner for p in posts)
    for k in range(0, len(todo), 12):  # 2 вызова на пост, лимит execute — 25
        chunk = todo[k:k + 12]
        res = v.api("execute", code=BATCH % (json.dumps([p["id"] for p in chunk]), owner, owner))
        for p, pair in zip(chunk, res):
            if not pair or not pair[0] or not pair[1]:
                continue  # ошибка в execute — пост добьёт следующий запуск
            likes, copies = pair[0], pair[1]
            data = {"likes": likes["items"] if len(likes["items"]) < 1000 else all_ids(p, "likes"),
                    "copies": copies["items"] if len(copies["items"]) < 1000 else all_ids(p, "copies")}
            json.dump(data, open(f"{v.OUT}/likes/{p['id']}.json", "w"))
        print(f"{min(k + 12, len(todo))}/{len(todo)}")
        time.sleep(0.4)

    if n > 1:
        return  # имена собирает финальный запуск без WORKERS
    # имена: users.get / groups.getById пачками
    people = json.load(open(f"{v.OUT}/people.json", encoding="utf-8")) if os.path.exists(f"{v.OUT}/people.json") else {}
    ids = set()
    for name in os.listdir(f"{v.OUT}/likes"):
        d = json.load(open(f"{v.OUT}/likes/{name}"))
        ids |= set(d["likes"]) | set(d["copies"])
    ids = [i for i in ids if str(i) not in people]
    users, groups = [i for i in ids if i > 0], [-i for i in ids if i < 0]
    for k in range(0, len(users), 1000):
        for u in v.api("users.get", user_ids=",".join(map(str, users[k:k + 1000]))):
            people[str(u["id"])] = f"{u.get('first_name', '')} {u.get('last_name', '')}".strip()
        time.sleep(0.4)
    for k in range(0, len(groups), 500):
        for g in v.api("groups.getById", group_ids=",".join(map(str, groups[k:k + 500])))["groups"]:
            people[str(-g["id"])] = g["name"]
        time.sleep(0.4)
    json.dump(people, open(f"{v.OUT}/people.json", "w", encoding="utf-8"), ensure_ascii=False)
    done = len(os.listdir(f"{v.OUT}/likes"))
    print(f"Готово: {done}/{len(posts)} постов, людей: {len(people)}")


if __name__ == "__main__":
    main()
