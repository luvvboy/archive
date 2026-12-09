# Лайки, кто лайкнул, комментарии и репосты к аватаркам паблика (альбом profile).
# Запуск: python3 avatars.py <access_token>. Итог: out/avatars_full.json
import json, os, sys, time
sys.path.insert(0, os.getcwd())
import vk_dump as v

OWNER = -204434810
items = v.api("photos.get", owner_id=OWNER, album_id="profile", count=1000, extended=1)["items"]
out = []
for ph in items:
    likers, offset = [], 0
    while True:  # до неполной страницы: счётчик VK бывает меньше реального списка
        r = v.api("likes.getList", type="photo", owner_id=OWNER, item_id=ph["id"], count=1000, offset=offset)
        likers += r["items"]
        offset += 1000
        time.sleep(0.4)
        if len(r["items"]) < 1000:
            break
    com, offset = {"items": [], "profiles": [], "groups": []}, 0
    while True:
        r = v.api("photos.getComments", owner_id=OWNER, photo_id=ph["id"], count=100, offset=offset, extended=1, need_likes=1)
        com["items"] += r["items"]; com["profiles"] += r.get("profiles", []); com["groups"] += r.get("groups", [])
        offset += 100
        time.sleep(0.4)
        if len(r["items"]) < 100:
            break
    out.append({"photo": ph, "likers": likers, "comments": com})
    print(ph["id"], "❤", ph.get("likes", {}).get("count"), "собрано", len(likers), "💬", len(com["items"]), "🔁", ph.get("reposts", {}).get("count"))

people = json.load(open(f"{v.OUT}/people.json", encoding="utf-8"))
missing = [i for a in out for i in a["likers"] if str(i) not in people and i > 0]
for k in range(0, len(missing), 1000):
    for u in v.api("users.get", user_ids=",".join(map(str, missing[k:k + 1000]))):
        people[str(u["id"])] = f"{u.get('first_name', '')} {u.get('last_name', '')}".strip()
json.dump(people, open(f"{v.OUT}/people.json", "w", encoding="utf-8"), ensure_ascii=False)
json.dump(out, open(f"{v.OUT}/avatars_full.json", "w", encoding="utf-8"), ensure_ascii=False)
print("готово:", len(out), "аватарок")
