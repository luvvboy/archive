# Сверка: у каждого поста есть файл лайков, и число собранных лайков совпадает со счётчиком поста.
# Счётчики в posts.json сняты раньше лайков, поэтому разница в пару штук — нормальна (кто-то снял/поставил лайк).
import json, os

posts = json.load(open("out/posts.json", encoding="utf-8"))
no_file, off, exp, got, reposts_pub, reposts_all = [], [], 0, 0, 0, 0
for p in posts:
    path = f"out/likes/{p['id']}.json"
    if not os.path.exists(path):
        no_file.append(p["id"])
        continue
    d = json.load(open(path))
    want, have = p.get("likes", {}).get("count", 0), len(d["likes"])
    exp += want
    got += have
    reposts_all += p.get("reposts", {}).get("count", 0)
    reposts_pub += len(d["copies"])
    if abs(want - have) > max(5, want * 0.02):
        off.append((p["id"], want, have))
print(f"постов: {len(posts)} | без файла: {len(no_file)} {no_file[:10]}")
print(f"лайков по счётчикам: {exp} | собрано: {got}")
print(f"репостов всего: {reposts_all} | публичных собрано: {reposts_pub}")
print(f"постов с расхождением >2%: {len(off)}")
for x in sorted(off, key=lambda x: -abs(x[1] - x[2]))[:15]:
    print("  пост", x[0], "счётчик", x[1], "собрано", x[2])
