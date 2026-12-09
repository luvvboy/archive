#!/usr/bin/env python3
"""Telegraph-архив из out/posts.json: страницы по месяцам (длинные — частями) + оглавление по годам.
Запуск: python3 telegraph_build.py [--dry]. Повторный запуск правит те же страницы (state в out/telegraph.json).
"""
import itertools, json, os, random, re, sys, threading, time, urllib.parse, urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

TITLE = "архив даунов здравомыслящих"
MSK = timezone(timedelta(hours=3))
LIMIT = 55_000  # Telegraph режет content > 64 КБ
MONTHS = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август",
          "сентябрь", "октябрь", "ноябрь", "декабрь"]
STATE = "out/telegraph.json"
OWNER = -204434810
GH = "https://raw.githubusercontent.com/luvvboy/archive/main/photos/"  # оригиналы фото, залитые на GitHub
DRY = "--dry" in sys.argv


class Flood(Exception):
    pass


def tg(method, **params):
    """Вызов Telegraph API. При FLOOD_WAIT бросает Flood(секунды) — решает вызывающий."""
    data = urllib.parse.urlencode({k: json.dumps(v, ensure_ascii=False) if isinstance(v, list) else v
                                   for k, v in params.items()}).encode()
    for attempt in range(6):
        try:
            with urllib.request.urlopen(f"https://api.telegra.ph/{method}", data, timeout=60) as r:
                resp = json.load(r)
        except OSError:  # сеть моргнула — повторяем
            time.sleep(3 * (attempt + 1))
            continue
        if resp["ok"]:
            return resp["result"]
        m = re.match(r"FLOOD_WAIT_(\d+)", resp["error"])
        if m:
            raise Flood(int(m.group(1)))
        if resp["error"] != "PAGE_SAVE_FAILED":  # временный сбой Telegraph — повторяем, остальное фатально
            sys.exit(f"Telegraph error: {resp['error']}")
        time.sleep(3 * (attempt + 1))
    sys.exit(f"Telegraph: {method} не проходит после 6 попыток")


def clean(text):
    return re.sub(r"\[(?:id|club|public)\d+\|([^\]]*)\]", r"\1", text)  # [id123|Имя] -> Имя


def biggest(photo):
    if photo.get("orig_photo"):
        return photo["orig_photo"]["url"]
    return max(photo["sizes"], key=lambda s: s.get("width", 0) * s.get("height", 0))["url"]


def body(post, names):
    """Текст + вложения одного поста (или репоста) как узлы Telegraph. names — имена файлов фото по порядку."""
    nodes = [{"tag": "p", "children": [line]} for line in clean(post.get("text", "")).split("\n") if line.strip()]
    for a in post.get("attachments", []):
        t, x = a["type"], a[a["type"]]
        if t == "photo":
            name = next(names)
            src = GH + name if os.path.exists(f"out/photos/{name}") else biggest(x)  # не скачалось — ссылка VK
            nodes.append({"tag": "figure", "children": [{"tag": "img", "attrs": {"src": src}}]})
        elif t == "video":
            nodes.append({"tag": "p", "children": [{"tag": "a", "attrs": {"href": f"https://vk.com/video{x['owner_id']}_{x['id']}"},
                                                    "children": ["🎬 " + (x.get("title") or "видео")]}]})
        elif t == "link":
            nodes.append({"tag": "p", "children": [{"tag": "a", "attrs": {"href": x["url"]}, "children": ["🔗 " + (x.get("title") or x["url"])]}]})
        elif t == "audio":
            nodes.append({"tag": "p", "children": [f"🎵 {x.get('artist', '')} — {x.get('title', '')}"]})
        elif t == "poll":
            nodes.append({"tag": "p", "children": ["📊 Опрос: " + x.get("question", "")]})
        elif t == "doc":
            nodes.append({"tag": "p", "children": [{"tag": "a", "attrs": {"href": x.get("url", "")}, "children": ["📎 " + x.get("title", "файл")]}]})
    return nodes


def post_nodes(p, detail=None):
    d = datetime.fromtimestamp(p["date"], MSK)
    names = (f"{p['id']}_{i}.jpg" for i in itertools.count(1))  # тот же порядок, что photos_of в vk_dump
    nodes = [{"tag": "h4", "children": [d.strftime("%d.%m.%Y %H:%M")]}] + body(p, names)
    for rep in p.get("copy_history", []):
        nodes.append({"tag": "blockquote", "children": ["🔁 Репост"]})
        nodes += body(rep, names)
    stats = f"❤ {p.get('likes', {}).get('count', 0)} · 💬 {p.get('comments', {}).get('count', 0)} · 🔁 {p.get('reposts', {}).get('count', 0)}"
    footer = [{"tag": "em", "children": [stats + " · "]}]
    if detail:
        footer += [{"tag": "a", "attrs": {"href": detail}, "children": ["кто комментировал и лайкнул"]}, " · "]
    footer.append({"tag": "a", "attrs": {"href": f"https://vk.com/wall{p['owner_id']}_{p['id']}"}, "children": ["пост в VK"]})
    nodes += [{"tag": "p", "children": footer}, {"tag": "hr"}]
    return nodes


def who(ids, people):
    return ", ".join(people.get(str(i), f"id{i}") for i in ids)


def comment_nodes(c, names, reply=False):
    if c.get("deleted"):
        return []
    who_ = names.get(c.get("from_id"), f"id{c.get('from_id')}")
    href = f"https://vk.com/{'id' if c.get('from_id', 0) > 0 else 'club'}{abs(c.get('from_id', 0))}"
    head = [{"tag": "a", "attrs": {"href": href}, "children": [("↳ " if reply else "") + who_]},
            {"tag": "em", "children": [f" · {datetime.fromtimestamp(c['date'], MSK).strftime('%d.%m.%Y %H:%M')} · ❤ {c.get('likes', {}).get('count', 0)}"]}]
    text = clean(c.get("text", ""))
    for a in c.get("attachments", []):
        if a["type"] == "photo":
            text += " [фото]"
        elif a["type"] == "sticker":
            text += " [стикер]"
        else:
            text += f" [{a['type']}]"
    return [{"tag": "blockquote" if reply else "p", "children": head + [{"tag": "br"}, text.strip() or "—"]}]


def detail_blocks(p, com, lk, people, head=None):
    """Страница поста: сам пост целиком, потом комментарии, кто репостнул, кто лайкнул. Каждый элемент — неразрывный блок."""
    blocks = [head or post_nodes(p)]  # пост с фото, текстом и ❤ 💬 🔁
    if com and com["items"]:
        names = {u["id"]: f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() for u in com["profiles"]}
        names |= {-g["id"]: g["name"] for g in com["groups"]}
        blocks.append([{"tag": "h4", "children": [f"💬 Комментарии ({p.get('comments', {}).get('count', 0)})"]}])
        for c in com["items"]:
            b = comment_nodes(c, names)
            for r in c.get("thread", {}).get("items", []):
                b += comment_nodes(r, names, reply=True)
            if b:
                blocks.append(b)
    for key, label in (("copies", "🔁 Репостнули"), ("likes", "❤ Лайкнули")):
        ids = (lk or {}).get(key) or []
        if ids:
            blocks.append([{"tag": "h4", "children": [f"{label} ({len(ids)})"]}])
            blocks += [[{"tag": "p", "children": [who(ids[k:k + 300], people)]}] for k in range(0, len(ids), 300)]
    return blocks


def size(nodes):
    return len(json.dumps(nodes, ensure_ascii=False).encode())


def split(blocks, where=None):
    """Режет блоки (пост, комментарий с ответами…) на страницы не больше LIMIT, не разрывая блок.
    where (список) — сюда пишется номер части, в которую попал каждый блок."""
    pages, cur = [], []
    for b in blocks:
        for n in ([b] if size(b) <= LIMIT else [[x] for x in b]):  # огромный блок — по узлам
            if cur and size(cur + n) > LIMIT:
                pages.append(cur)
                cur = []
            cur += n
        if where is not None:
            where.append(len(pages))
    return pages + [cur]


def load(path):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None


def tops(posts, people, link, top=100, extra=()):
    """Страницы топов: [(key, заголовок, блоки)]. link(pid) — адрес страницы поста.
    extra — аватарки (лайки/комментарии самих фото): идут в топы людей и комментариев,
    а в топы постов — только те, что не публиковались постом на стене (иначе двойной счёт)."""
    names = {int(k): v for k, v in people.items()}
    authors, author_likes, comments = Counter(), Counter(), []
    sources = [(link(p["id"]), load(f"out/comments/{p['id']}.json")) for p in posts] + [(e["_link"], e["_com"]) for e in extra]
    for url, com in sources:
        if not com:
            continue
        names |= {u["id"]: f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() for u in com["profiles"]}
        names |= {-g["id"]: g["name"] for g in com["groups"]}
        for c in com["items"]:
            for x in [c] + c.get("thread", {}).get("items", []):
                if x.get("deleted"):
                    continue
                a, lk = x.get("from_id"), x.get("likes", {}).get("count", 0)
                authors[a] += 1
                author_likes[a] += lk
                tags = " ".join({"photo": "[фото]", "sticker": "[стикер]"}.get(t["type"], f"[{t['type']}]") for t in x.get("attachments", []))
                comments.append((lk, url, a, (clean(x.get("text", "")) + " " + tags).strip(), x["date"]))
    likers, reposters, have = Counter(), Counter(), 0
    for p in posts:
        lk = load(f"out/likes/{p['id']}.json")
        if lk:
            have += 1
            likers.update(lk["likes"])
            reposters.update(lk["copies"])
    for e in extra:
        likers.update(e["_likers"])
    cands = list(posts) + [e for e in extra if not e["_in_posts"]]
    plink = lambda p: p.get("_link") or link(p["id"])

    def person(i):
        href = f"https://vk.com/{'id' if i > 0 else 'club'}{abs(i)}"
        return {"tag": "a", "attrs": {"href": href}, "children": [names.get(i) or f"id{i}"]}

    def snippet(p):
        if "_link" in p:
            return "🖼 аватарка"
        t = clean(p.get("text", "") or "".join(r.get("text", "") for r in p.get("copy_history", []))).replace("\n", " ")
        if t:
            return (t[:80] + "…") if len(t) > 80 else t
        atts = p.get("attachments", []) + [a for r in p.get("copy_history", []) for a in r.get("attachments", [])]
        kinds = Counter(a["type"] for a in atts)
        parts = [f"{icon} {kinds[k]} {word}" if kinds[k] > 1 else f"{icon} {word}" for k, icon, word in
                 (("photo", "📷", "фото"), ("video", "🎬", "видео"), ("audio", "🎵", "аудио"), ("doc", "📎", "файл"), ("poll", "📊", "опрос")) if kinds[k]]
        return ", ".join(parts) or "(без текста)"

    def day(ts):
        return datetime.fromtimestamp(ts, MSK).strftime("%d.%m.%Y")

    cnt = lambda p, m: p.get(m, {}).get("count", 0)
    total = lambda p: cnt(p, "likes") + cnt(p, "comments") + cnt(p, "reposts")

    def post_top(metric, label):
        best = sorted(cands, key=lambda p: -cnt(p, metric))[:top]
        return [[{"tag": "p", "children": [f"{n}. ", {"tag": "a", "attrs": {"href": plink(p)}, "children": [day(p["date"])]},
                                           f" — {label} {cnt(p, metric)} — {snippet(p)}"]}] for n, p in enumerate(best, 1)]

    def people_top(counter, label):
        return [[{"tag": "p", "children": [f"{n}. ", person(i), f" — {label} {c}"]}]
                for n, (i, c) in enumerate(counter.most_common(top), 1)]

    def total_top():
        best = sorted(cands, key=lambda p: -total(p))[:top]
        return [[{"tag": "p", "children": [f"{n}. ", {"tag": "a", "attrs": {"href": plink(p)}, "children": [day(p["date"])]},
                                           f" — всего {total(p)} (❤ {cnt(p, 'likes')} · 💬 {cnt(p, 'comments')} · 🔁 {cnt(p, 'reposts')}) — {snippet(p)}"]}]
                for n, p in enumerate(best, 1)]

    best_comments = sorted(comments, key=lambda x: -x[0])[:top]
    pages = [
        ("top-post-total", "🔥 Самые популярные посты (лайки + комментарии + репосты)", total_top()),
        ("top-post-likes", "❤ Самые залайканные посты", post_top("likes", "❤")),
        ("top-post-comments", "💬 Самые комментируемые посты", post_top("comments", "💬")),
        ("top-post-reposts", "🔁 Самые репостнутые посты", post_top("reposts", "🔁")),
        ("top-comment-likes", "🏆 Самые залайканные комментарии",
         [[{"tag": "p", "children": [f"{n}. ", person(a), f" — ❤ {lk} — ", {"tag": "a", "attrs": {"href": url}, "children": [day(ts)]},
                                     {"tag": "br"}, (t[:200] + "…" if len(t) > 200 else t) or "(без текста)"]}]
          for n, (lk, url, a, t, ts) in enumerate(best_comments, 1)]),
        ("top-commenters", "✍️ Кто больше всех комментировал", people_top(authors, "💬")),
        ("top-comment-authors-likes", "⭐ Чьи комментарии собрали больше всего лайков", people_top(author_likes, "❤")),
    ]
    if have == len(posts):  # по неполным лайкам топ врал бы
        pages += [("top-likers", "👍 Кто больше всех лайкал посты", people_top(likers, "❤")),
                  ("top-reposters", "📣 Кто больше всех репостил", people_top(reposters, "🔁"))]
    else:
        print(f"топы лайкеров/репостеров пропущены: лайки собраны для {have}/{len(posts)} постов")
    return pages


def main():
    posts = sorted(json.load(open("out/posts.json", encoding="utf-8")), key=lambda p: p["date"])
    people = load("out/people.json") or {}
    by_month = defaultdict(list)
    for p in posts:
        d = datetime.fromtimestamp(p["date"], MSK)
        by_month[(d.year, d.month)].append(p)

    details = {}
    for p in posts:
        com, lk = load(f"out/comments/{p['id']}.json"), load(f"out/likes/{p['id']}.json")
        if (com and com["items"]) or (lk and (lk["likes"] or lk["copies"])):
            details[p["id"]] = split(detail_blocks(p, com, lk, people))
    print(f"Постов: {len(posts)}, страниц постов: {sum(map(len, details.values()))}")
    if DRY:
        big = max(details.items(), key=lambda kv: len(kv[1]))
        print("самый длинный пост:", big[0], len(big[1]), "стр.")
        for key, title, blocks in tops(posts, people, lambda pid: f"post-{pid}"):
            print(f"\n== {title} ({len(split(blocks))} стр.)")
            for b in blocks[:5]:
                print("  ", "".join(x if isinstance(x, str) else "".join(c for c in x.get("children", []) if isinstance(c, str))
                                    for x in b[0]["children"])[:150])
        return

    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    if "token" not in state:
        acc = tg("createAccount", short_name="archive", author_name=TITLE)
        state |= {"token": acc["access_token"], "auth_url": acc["auth_url"], "pages": {}}
    # лимит Telegraph — на аккаунт: при FLOOD_WAIT создаём страницы новым аккаунтом; owner помнит, чей токен правит страницу
    state.setdefault("tokens", [state["token"]])
    state.setdefault("owner", {})
    lock, local = threading.Lock(), threading.local()  # потоки: у каждого свой аккаунт Telegraph

    def save():
        tmp = STATE + ".tmp"  # атомарная запись: обрыв не оставит битый state
        json.dump(state, open(tmp, "w"), ensure_ascii=False)
        os.replace(tmp, STATE)
    save()

    def new_account():
        while True:
            try:
                acc = tg("createAccount", short_name="archive", author_name=TITLE)
                break
            except Flood as f:  # создание аккаунтов Telegraph тоже ограничено (по IP) — ждём
                time.sleep(f.args[0] + 1)
        with lock:
            state["tokens"].append(acc["access_token"])
            save()
            return len(state["tokens"]) - 1
    edited = set(state.get("edited", []))  # страницы, уже обновлённые в этом прогоне (для докачки после сбоя)

    def put(key, title, content):
        """createPage или editPage по сохранённому пути — повторный запуск не плодит дубли."""
        path = state["pages"].get(key)
        if path and key in edited and not key.startswith(("20", "index")):
            return f"https://telegra.ph/{path}"
        if path and os.environ.get("REUSE") and key.startswith(("post-", "20")):  # REUSE: посты и месяцы не трогать
            return f"https://telegra.ph/{path}"
        if path:
            tok = state["tokens"][state["owner"].get(key, 0)]
            while True:
                try:
                    r = tg(f"editPage/{path}", access_token=tok, title=title, content=content, author_name=TITLE)
                    break
                except Flood as f:  # править чужим аккаунтом нельзя — ждём
                    print(f"editPage {key}: FLOOD_WAIT {f.args[0]} c", flush=True)
                    time.sleep(f.args[0] + 1)
        else:
            if getattr(local, "acc", None) is None:
                local.acc = new_account()
            while True:
                try:
                    r = tg("createPage", access_token=state["tokens"][local.acc], title=title, content=content, author_name=TITLE)
                    break
                except Flood:
                    local.acc = new_account()
            with lock:
                state["pages"][key] = r["path"]
                state["owner"][key] = local.acc
        with lock:
            edited.add(key)
            state["edited"] = sorted(edited)
            save()
        return r["url"]

    def ensure(key, title):
        """Адрес страницы: существующей или только что созданной заглушки (навигации нужны адреса заранее)."""
        if key in state["pages"]:
            return f"https://telegra.ph/{state['pages'][key]}"
        if getattr(local, "acc", None) is None:
            local.acc = new_account()
        while True:
            try:
                r = tg("createPage", access_token=state["tokens"][local.acc], title=title, content=["…"], author_name=TITLE)
                break
            except Flood:
                local.acc = new_account()
        with lock:
            state["pages"][key] = r["path"]
            state["owner"][key] = local.acc
            save()
        return r["url"]

    A = lambda text, href: {"tag": "a", "attrs": {"href": href}, "children": [text]}
    P = lambda *children: {"tag": "p", "children": list(children)}

    def sep(items):  # [a, b, c] -> [a, " · ", b, " · ", c]
        return [x for i, it in enumerate(items) for x in ([" · "] if i else []) + [it]]

    def publish(key, title, parts, top=()):
        """Части страницы с навигацией «Части: 1 · 2 · 3» и «← назад / дальше →»; top — общая шапка всех частей."""
        n = len(parts)
        urls = [ensure(f"{key}-{i + 1}", title) for i in range(n)]
        for i, part in enumerate(parts):
            nav_top, nav_bottom = [], []
            if n > 1:
                nums = [{"tag": "b", "children": [str(j + 1)]} if j == i else A(str(j + 1), u) for j, u in enumerate(urls)]
                nav_top = [P("Части: ", *sep(nums))]
                pn = ([A("← назад", urls[i - 1])] if i else []) + ([A(f"дальше → часть {i + 2}/{n}", urls[i + 1])] if i + 1 < n else [])
                nav_bottom = [P(*sep(pn)), P("Части: ", *sep(nums))]
            content = list(top) + nav_top + part + nav_bottom + list(top)
            put(f"{key}-{i + 1}", title + (f" ({i + 1}/{n})" if n > 1 else ""), content)
        return urls

    post_by_id = {p["id"]: p for p in posts}
    vk = lambda pid: f"https://vk.com/wall{post_by_id[pid]['owner_id']}_{pid}"
    index_url = ensure("index", TITLE)
    home = A("🏠 Оглавление", index_url)
    month_name = lambda y, m: f"{MONTHS[m - 1].capitalize()} {y}"
    day_of = lambda pid: datetime.fromtimestamp(post_by_id[pid]["date"], MSK).strftime("%d.%m.%Y")

    # 1) адреса всех страниц постов
    detail_urls = {pid: [ensure(f"post-{pid}-{i + 1}", f"Пост от {day_of(pid)} · {TITLE}") for i in range(len(parts))]
                   for pid, parts in details.items()}
    detail_url = {pid: u[0] for pid, u in detail_urls.items()}
    print("адреса страниц постов готовы", flush=True)

    # 2) части месяцев и в какой части лежит каждый пост
    months = sorted(by_month)
    month_parts, month_urls, post_back = {}, {}, {}
    for (y, m) in months:
        k, where = f"{y}-{m:02d}", []
        parts = split([post_nodes(p, detail_url.get(p["id"])) for p in by_month[(y, m)]], where)
        month_parts[k] = parts
        month_urls[k] = [ensure(f"{k}-{i + 1}", f"{month_name(y, m)} · {TITLE}") for i in range(len(parts))]
        for p, w in zip(by_month[(y, m)], where):
            label = month_name(y, m) + (f", ч.{w + 1}" if len(parts) > 1 else "")
            post_back[p["id"]] = A(f"⬅ {label}", month_urls[k][w])

    # 3) страницы постов: сверху и снизу — назад к своему месяцу и в оглавление
    def one(item):
        pid, parts = item
        publish(f"post-{pid}", f"Пост от {day_of(pid)} · {TITLE}", parts, top=[P(post_back[pid], " · ", home)])
        return pid

    items = list(details.items())
    random.shuffle(items)  # соседние посты — один аккаунт Telegraph; вперемешку потоки не ждут лимит одного аккаунта
    with ThreadPoolExecutor(int(os.environ.get("THREADS", 6))) as ex:  # страницы постов независимы — параллельно
        for n, _ in enumerate(ex.map(one, items), 1):
            if n % 200 == 0:
                print(f"страницы постов: {n}/{len(details)}", flush=True)

    # 4) аватарки
    avatars = load("out/avatar_urls.json") or []  # [[<unixtime>_<id>.jpg, url VK]], файлы лежат в avatars/ на GitHub
    full = {a["photo"]["id"]: a for a in load("out/avatars_full.json") or []}  # лайки/комментарии самих фото
    extra, avatar_page = [], None  # extra — аватарки как «посты» для топов
    if avatars:
        avatars_url = ensure("avatars-1", f"🖼 Аватарки паблика · {TITLE}")
        back_av = A("⬅ Аватарки паблика", avatars_url)
        avatar_post = {a["photo"]["id"]: p["id"] for p in posts for a in p.get("attachments", []) if a["type"] == "photo"}
        nodes = [{"tag": "p", "children": [f"Все аватарки паблика по порядку: {len(avatars)} шт."]}]
        for name, _ in sorted(avatars, key=lambda a: int(a[0].split("_")[0])):
            ts, phid = int(name.split("_")[0]), int(name.split("_")[1].split(".")[0])
            src = GH.replace("/photos/", "/avatars/") + name
            photo_url = f"https://vk.com/photo{OWNER}_{phid}"
            d = datetime.fromtimestamp(ts, MSK).strftime("%d.%m.%Y %H:%M")
            a = full.get(phid)
            links = []
            if a:
                ph = a["photo"]
                fake = {"id": phid, "owner_id": OWNER, "date": ts, "text": ph.get("text", ""), "comments": ph.get("comments", {})}
                c_ = lambda m: ph.get(m, {}).get("count", 0)
                head = [{"tag": "h4", "children": [f"Аватарка от {d}"]},
                        {"tag": "figure", "children": [{"tag": "img", "attrs": {"src": src}}]},
                        P({"tag": "em", "children": [f"❤ {c_('likes')} · 💬 {c_('comments')} · 🔁 {c_('reposts')} · "]}, A("фото в VK", photo_url)),
                        {"tag": "hr"}]
                parts = split(detail_blocks(fake, a["comments"], {"likes": a["likers"], "copies": []}, people, head=head))
                url = publish(f"avatar-{phid}", f"Аватарка от {d[:10]} · {TITLE}", parts, top=[P(back_av, " · ", home)])[0]
                extra.append({"date": ts, "likes": ph.get("likes", {}), "comments": ph.get("comments", {}),
                              "reposts": ph.get("reposts", {}), "_link": url, "_com": a["comments"],
                              "_likers": a["likers"], "_in_posts": phid in avatar_post})
                links = [{"tag": "em", "children": [f"❤ {c_('likes')} · 💬 {c_('comments')} · 🔁 {c_('reposts')} · "]},
                         A("кто комментировал и лайкнул", url), " · "]
            pid = avatar_post.get(phid)  # смена аватарки бывает постом на стене
            if pid:
                links += [A("пост на стене", detail_url.get(pid) or vk(pid)), " · "]
            links.append(A("фото в VK", photo_url))
            nodes += [{"tag": "h4", "children": [d]}, {"tag": "figure", "children": [{"tag": "img", "attrs": {"src": src}}]},
                      P(*links), {"tag": "hr"}]
        avatar_page = ("🖼 Аватарки паблика", publish("avatars", f"🖼 Аватарки паблика · {TITLE}", split([[n] for n in nodes]), top=[P(home)])[0])

    # 5) топы
    top_urls = [(title, publish(key, f"{title} · {TITLE}", split(blocks), top=[P(home)])[0])
                for key, title, blocks in tops(posts, people, lambda pid: detail_url.get(pid) or vk(pid), extra=extra)]
    if avatar_page:
        top_urls.append(avatar_page)
    print("топы готовы:", len(top_urls))

    # 6) месяцы: оглавление, соседние месяцы, годы
    years = sorted({y for y, m in months})
    for i, (y, m) in enumerate(months):
        k = f"{y}-{m:02d}"
        nav = [home]
        if i:
            py, pm = months[i - 1]
            nav.append(A(f"← {month_name(py, pm)}", month_urls[f"{py}-{pm:02d}"][0]))
        if i + 1 < len(months):
            ny, nm = months[i + 1]
            nav.append(A(f"{month_name(ny, nm)} →", month_urls[f"{ny}-{nm:02d}"][0]))
        year_nav = P("Годы: ", *sep([{"tag": "b", "children": [str(yy)]} if yy == y else A(str(yy), f"{index_url}#{yy}") for yy in years]))
        publish(k, f"{month_name(y, m)} · {TITLE}", month_parts[k], top=[P(*sep(nav)), year_nav])
        print(k, "готово", month_urls[k][0])

    sm = lambda m: sum(p.get(m, {}).get("count", 0) for p in posts)
    photos = sum(len([a for a in p.get("attachments", []) + [a for r in p.get("copy_history", []) for a in r.get("attachments", [])]
                      if a["type"] == "photo"]) for p in posts)
    index = [{"tag": "p", "children": [f"Все посты паблика до 20 марта 2024 года: {len(posts)} постов. "
                                       "Внутри каждого месяца посты идут от старых к новым."]},
             {"tag": "p", "children": [{"tag": "b", "children": ["Всего:"]}] + [
                 x for line in (f"❤ {sm('likes'):,} лайков", f"💬 {sm('comments'):,} комментариев", f"🔁 {sm('reposts'):,} репостов",
                                f"👁 {sm('views'):,} просмотров", f"📷 {photos:,} фото")
                 for x in ({"tag": "br"}, line.replace(",", " "))]},  # по строке на цифру — на телефоне не переносится
             P("Годы: ", *sep([A(str(y), f"{index_url}#{y}") for y in years]))]
    index += [{"tag": "h3", "children": ["Топы и разное"]},
              {"tag": "ul", "children": [{"tag": "li", "children": [A(t, u)]} for t, u in top_urls]}]
    if avatars:  # последняя аватарка — шапкой главной страницы
        last = max(avatars, key=lambda a: int(a[0].split("_")[0]))[0]
        index.insert(0, {"tag": "figure", "children": [{"tag": "img", "attrs": {"src": GH.replace("/photos/", "/avatars/") + last}}]})
    for y in years:
        index.append({"tag": "h3", "children": [str(y)]})
        items = []
        for (yy, m) in months:
            if yy != y:
                continue
            urls = month_urls[f"{y}-{m:02d}"]
            li = [A(MONTHS[m - 1].capitalize(), urls[0]), f" — {len(by_month[(yy, m)])} постов"]
            for i, u in enumerate(urls[1:], 2):
                li += [" · ", A(f"ч.{i}", u)]
            items.append({"tag": "li", "children": li})
        index.append({"tag": "ul", "children": items})
    assert size(index) < 64_000, "оглавление не влезло в одну страницу"
    print("ОГЛАВЛЕНИЕ:", put("index", TITLE, index))
    state.pop("edited", None)
    save()


if __name__ == "__main__":
    main()
