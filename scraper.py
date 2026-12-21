import json
import os
import sys
from datetime import datetime

import requests
from bs4 import BeautifulSoup

URLS = {
    "schedule": "https://spb.ranepa.ru/raspisanie/ekonomicheskaya-bezopasnost-eb-5-23-01-eb-5-23-02/",
    "session": "https://spb.ranepa.ru/raspisanie/eb-5-23-01-02/",
}
WEEKDAYS = {"Пн.", "Вт.", "Ср.", "Чт.", "Пт.", "Сб.", "Вс."}


def fetch_schedule(url):
    """Return parsed rows, or None when the source cannot be trusted.

    None is deliberately different from []: a failed/changed source must
    never be allowed to erase the last known good schedule.
    """
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
        )
    }
    try:
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
    except requests.RequestException as exc:
        print(f"Ошибка загрузки {url}: {exc}", file=sys.stderr)
        return None

    soup = BeautifulSoup(response.text, "html.parser")
    table = soup.find("table")
    if table is None:
        print(f"На странице {url} не найдена таблица расписания", file=sys.stderr)
        return None

    schedule = []
    for row in table.find_all("tr"):
        cols = row.find_all(["td", "th"])
        texts = [col.get_text(" ", strip=True) for col in cols]
        if len(texts) < 6 or texts[0] not in WEEKDAYS:
            continue

        # The source table normally has 10 columns. Keep optional cells safe
        # in case the university changes its markup.
        schedule.append({
            "day": texts[0],
            "date": texts[1] if len(texts) > 1 else "",
            "month": texts[2] if len(texts) > 2 else "",
            "time": texts[3] if len(texts) > 3 else "",
            "group": texts[4] if len(texts) > 4 else "",
            "type": texts[5] if len(texts) > 5 else "",
            "subject": texts[6] if len(texts) > 6 else "",
            "teacher": texts[8] if len(texts) > 8 else "",
            "room": texts[9] if len(texts) > 9 else "",
        })

    if not schedule:
        print(
            f"Не удалось распознать ни одной строки расписания на {url}; "
            "старые данные сохранены",
            file=sys.stderr,
        )
        return None

    return schedule


def get_diff(old, new):
    old_set = {json.dumps(item, sort_keys=True, ensure_ascii=False) for item in old}
    new_set = {json.dumps(item, sort_keys=True, ensure_ascii=False) for item in new}
    added = [json.loads(item) for item in new_set - old_set]
    removed = [json.loads(item) for item in old_set - new_set]

    changes = []
    if added:
        changes.append(f"Добавлено пар: {len(added)}")
    if removed:
        changes.append(f"Удалено/изменено пар: {len(removed)}")
    return changes


def main():
    os.makedirs("data", exist_ok=True)
    changelog = []
    errors = []

    for key, url in URLS.items():
        filename = f"data/{key}.json"
        new_data = fetch_schedule(url)

        # Never replace a good local file with an empty/failed scrape.
        if not new_data:
            errors.append(key)
            continue

        old_data = []
        if os.path.exists(filename):
            try:
                with open(filename, "r", encoding="utf-8") as file:
                    loaded = json.load(file)
                if isinstance(loaded, list):
                    old_data = loaded
            except (OSError, json.JSONDecodeError) as exc:
                print(f"Не удалось прочитать {filename}: {exc}", file=sys.stderr)

        diff = get_diff(old_data, new_data)
        if diff:
            changelog.append(f"{key.capitalize()}: " + ", ".join(diff))

        temp_filename = filename + ".tmp"
        with open(temp_filename, "w", encoding="utf-8") as file:
            json.dump(new_data, file, ensure_ascii=False, indent=2)
            file.write("\n")
        os.replace(temp_filename, filename)
        print(f"{filename}: сохранено записей — {len(new_data)}")

    if changelog:
        log_data = {
            "date": datetime.now().strftime("%d.%m.%Y в %H:%M"),
            "changes": changelog,
        }
        with open("data/changelog.json", "w", encoding="utf-8") as file:
            json.dump(log_data, file, ensure_ascii=False, indent=2)
            file.write("\n")

    if errors:
        print(
            "Обновление не полностью выполнено для: "
            + ", ".join(errors)
            + ". Последние корректные данные не затронуты.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
