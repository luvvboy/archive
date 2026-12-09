# Качает фото по списку [[имя, url], ...] в папку, 16 потоков, пропуская уже скачанные.
# Запуск: python3 fetch_photos.py photo_urls.json <папка>
import json, os, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor

urls, dest = json.load(open(sys.argv[1])), sys.argv[2]
os.makedirs(dest, exist_ok=True)


def get(job):
    name, url = job
    path = os.path.join(dest, name)
    if os.path.exists(path):
        return 1
    try:
        urllib.request.urlretrieve(url, path + ".part")
        os.replace(path + ".part", path)  # недокачанный файл не примется за готовый
        return 1
    except Exception as e:
        print("fail", name, e, flush=True)
        return 0


with ThreadPoolExecutor(16) as ex:
    ok = sum(ex.map(get, urls))
print(f"готово {ok}/{len(urls)}")
