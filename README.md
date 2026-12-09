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
