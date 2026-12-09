# архив даунов здравомыслящих

Архив стены паблика: все посты до 20 марта 2024 года включительно.

Читать в Telegram: https://telegra.ph/arhiv-daunov-zdravomyslyashchih-12-09

| Где | Что |
|---|---|
| `avatars/` | все аватарки паблика, имя файла: `<unix-время>_<id>.jpg` |
| `photos/` | фото из постов в исходном качестве, имя файла: `<id поста>_<номер фото>.jpg` |
| `data/posts.csv` | посты: дата, текст, лайки, репосты, комментарии, просмотры, ссылка на VK |
| `data/comments.csv` | все комментарии с ответами: автор, дата, текст, лайки (`reply_to` — id родительского комментария) |
| `data/likes_<год>.csv` | кто лайкнул (`like`) и кто репостнул (`repost`) каждый пост; профиль: `https://vk.com/id<vk_id>` |
| `data/avatars.csv`, `avatars_likes.csv`, `avatars_comments.csv` | аватарки: лайки, кто лайкнул, комментарии |
| `data/posts.json`, `data/comments/`, `data/likes/`, `data/people.json`, `data/avatars_full.json` | полные исходные данные VK API |

Репосты — только публичные (на открытые стены).

## Как пересобрать архив в Telegraph

Если страницы Telegraph удалят или заблокируют, архив собирается заново из этого репозитория.
Ссылки получатся новые: адрес страницы Telegraph выбрать нельзя.

```bash
git clone https://github.com/luvvboy/archive && cd archive
mkdir -p out && cp -r data/* out/ && ln -s ../photos out/photos
python3 tools/telegraph_build.py --dry          # проверка без публикации
THREADS=24 python3 tools/telegraph_build.py     # публикация, ~30–60 минут
```

Нужен только Python 3, без библиотек. Фото и аватарки берутся по прямым ссылкам из этого репозитория.
Ключи от новых страниц появятся в `out/telegraph.json`: сохраните его, без него страницы потом не поправить. В репозиторий его не класть.

| Скрипт | Что делает |
|---|---|
| `tools/telegraph_build.py` | собирает и публикует архив в Telegraph |
| `tools/vk_dump.py` | скачивает посты стены VK (нужен токен VK) |
| `tools/comments.py`, `likes.py`, `avatars.py` | комментарии, лайки/репосты, аватарки (нужен токен VK) |
| `tools/check_likes.py` | сверка собранных лайков со счётчиками |
| `tools/fetch_photos.py` | скачивание фото по списку ссылок |
