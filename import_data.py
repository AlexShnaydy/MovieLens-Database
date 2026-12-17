import argparse
import csv
import re
import sys
from collections import Counter
from datetime import datetime, timezone

import mysql.connector

from config import DATA_DIR, DB_HOST, DB_NAME, DB_PORT, ROOT_PASSWORD, ROOT_USER

ALLOWED_RATINGS = {0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0}
TITLE_YEAR_RE = re.compile(r"^(.*?)\s*\((\d{4})\)\s*$")
CHUNK = 10000
TABLES_CLEAR_ORDER = ["ratings_audit", "tags", "ratings", "movie_genres", "movies", "genres", "users"]


def split_title_year(raw_title):
    raw_title = raw_title.strip()
    match = TITLE_YEAR_RE.match(raw_title)
    if match and match.group(1):
        year = int(match.group(2))
        if 1870 <= year <= 2100:
            return match.group(1), year
    return raw_title, None


def to_utc_naive(unix_seconds):
    return datetime.fromtimestamp(int(unix_seconds), tz=timezone.utc).replace(tzinfo=None)


def read_csv(name):
    path = DATA_DIR / name
    if not path.exists():
        sys.exit("Не найден файл {}.\nРаспакуй ml-latest-small.zip в папку data/ (см. README).".format(path))
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def insert_many(cur, sql, rows):
    for start in range(0, len(rows), CHUNK):
        cur.executemany(sql, rows[start:start + CHUNK])


def prepare_movies(movies_csv):
    movies, links, genre_names = [], [], set()
    for row in movies_csv:
        movie_id = int(row["movieId"])
        title, year = split_title_year(row["title"])
        movies.append((movie_id, title, year))
        raw_genres = row["genres"].strip()
        if raw_genres and raw_genres != "(no genres listed)":
            for name in raw_genres.split("|"):
                genre_names.add(name)
                links.append((movie_id, name))
    return movies, links, genre_names


def prepare_ratings(ratings_csv, movie_ids):
    good, problems, seen_pairs, first_seen = [], Counter(), set(), {}
    for row in ratings_csv:
        try:
            user_id = int(row["userId"])
            movie_id = int(row["movieId"])
            rating = float(row["rating"])
            rated_at = to_utc_naive(row["timestamp"])
        except (KeyError, ValueError, TypeError):
            problems["строка нечитаема"] += 1
            continue
        if rating not in ALLOWED_RATINGS:
            problems["оценка вне допустимого набора"] += 1
        elif movie_id not in movie_ids:
            problems["фильма нет в movies.csv"] += 1
        elif (user_id, movie_id) in seen_pairs:
            problems["повторная оценка того же фильма"] += 1
        else:
            seen_pairs.add((user_id, movie_id))
            good.append((user_id, movie_id, rating, rated_at))
            if user_id not in first_seen or rated_at < first_seen[user_id]:
                first_seen[user_id] = rated_at
    return good, first_seen, problems


def prepare_tags(tags_csv, movie_ids):
    good, problems, first_seen = [], Counter(), {}
    for row in tags_csv:
        try:
            user_id = int(row["userId"])
            movie_id = int(row["movieId"])
            tag = row["tag"].strip()
            tagged_at = to_utc_naive(row["timestamp"])
        except (KeyError, ValueError, TypeError):
            problems["строка нечитаема"] += 1
            continue
        if not tag:
            problems["пустой тег"] += 1
        elif movie_id not in movie_ids:
            problems["фильма нет в movies.csv"] += 1
        else:
            good.append((user_id, movie_id, tag[:255], tagged_at))
            if user_id not in first_seen or tagged_at < first_seen[user_id]:
                first_seen[user_id] = tagged_at
    return good, first_seen, problems


def print_report(cur, skipped):
    print("\nОтчёт о загрузке")

    print("\nСтрок в таблицах:")
    for table in ["movies", "genres", "movie_genres", "users", "ratings", "tags"]:
        cur.execute("SELECT COUNT(*) FROM " + table)
        print("  {:<13}{:>8}".format(table, cur.fetchone()[0]))

    print("\nКачество данных:")
    checks = [
        ("фильмов без года выпуска", "SELECT COUNT(*) FROM movies WHERE release_year IS NULL"),
        ("фильмов без жанра",
         "SELECT COUNT(*) FROM movies m LEFT JOIN movie_genres mg ON mg.movie_id = m.movie_id "
         "WHERE mg.movie_id IS NULL"),
        ("фильмов без единой оценки",
         "SELECT COUNT(*) FROM movies m LEFT JOIN ratings r ON r.movie_id = m.movie_id "
         "WHERE r.movie_id IS NULL"),
    ]
    for label, sql in checks:
        cur.execute(sql)
        print("  {:<28}{:>6}".format(label, cur.fetchone()[0]))
    if skipped:
        for reason, count in sorted(skipped.items()):
            print("  пропущено строк ({}): {}".format(reason, count))
    else:
        print("  некорректных строк в файлах не найдено")

    print("\nРаспределение оценок:")
    cur.execute("SELECT rating, COUNT(*) FROM ratings GROUP BY rating ORDER BY rating")
    rows = cur.fetchall()
    for rating, count in rows:
        print("  {:>3}  {:>6}".format(str(rating), count))

    print("\nСредняя оценка по жанрам (топ-5):")
    cur.execute(
        "SELECT g.name, COUNT(*), ROUND(AVG(r.rating), 2) "
        "FROM ratings r, movie_genres mg, genres g "
        "WHERE r.movie_id = mg.movie_id AND mg.genre_id = g.genre_id "
        "GROUP BY g.genre_id, g.name ORDER BY AVG(r.rating) DESC LIMIT 5"
    )
    for name, count, avg in cur.fetchall():
        print("  {:<12} оценок: {:>6}  средняя: {}".format(name, count, avg))


def main():
    parser = argparse.ArgumentParser(description="Загрузка MovieLens в MySQL")
    parser.add_argument("--reset", action="store_true", help="очистить таблицы перед загрузкой")
    args = parser.parse_args()

    print("Читаю CSV из {} ...".format(DATA_DIR))
    movies_csv = read_csv("movies.csv")
    ratings_csv = read_csv("ratings.csv")
    tags_csv = read_csv("tags.csv")

    movies, movie_genre_links, genre_names = prepare_movies(movies_csv)
    movie_ids = {m[0] for m in movies}
    ratings, rating_first_seen, rating_problems = prepare_ratings(ratings_csv, movie_ids)
    tags, tag_first_seen, tag_problems = prepare_tags(tags_csv, movie_ids)

    skipped = Counter()
    for reason, count in rating_problems.items():
        skipped["оценки: " + reason] += count
    for reason, count in tag_problems.items():
        skipped["теги: " + reason] += count

    user_first_seen = dict(rating_first_seen)
    for user_id, moment in tag_first_seen.items():
        if user_id not in user_first_seen or moment < user_first_seen[user_id]:
            user_first_seen[user_id] = moment
    users = [(uid, "user_{}".format(uid), moment) for uid, moment in sorted(user_first_seen.items())]

    try:
        conn = mysql.connector.connect(
            host=DB_HOST, port=DB_PORT, user=ROOT_USER, password=ROOT_PASSWORD, database=DB_NAME
        )
    except mysql.connector.Error as err:
        sys.exit(
            "Не удалось подключиться к MySQL ({}:{}): {}\n"
            "Проверь, что контейнер запущен: docker compose ps (статус должен быть healthy).".format(
                DB_HOST, DB_PORT, err
            )
        )
    cur = conn.cursor(buffered=True)

    try:
        cur.execute("SELECT COUNT(*) FROM movies")
        already_loaded = cur.fetchone()[0] > 0
        if already_loaded and not args.reset:
            sys.exit("В базе уже есть данные. Чтобы загрузить заново, запусти: python3 import_data.py --reset")

        if args.reset:
            print("Очищаю таблицы ...")
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            for table in TABLES_CLEAR_ORDER:
                cur.execute("TRUNCATE TABLE " + table)
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")

        print("Загружаю данные ...")
        insert_many(cur, "INSERT INTO genres (name) VALUES (%s)", [(name,) for name in sorted(genre_names)])
        cur.execute("SELECT name, genre_id FROM genres")
        genre_ids = {name: genre_id for name, genre_id in cur.fetchall()}

        insert_many(cur, "INSERT INTO movies (movie_id, title, release_year) VALUES (%s, %s, %s)", movies)
        insert_many(
            cur,
            "INSERT INTO movie_genres (movie_id, genre_id) VALUES (%s, %s)",
            [(movie_id, genre_ids[name]) for movie_id, name in movie_genre_links],
        )
        insert_many(cur, "INSERT INTO users (user_id, username, created_at) VALUES (%s, %s, %s)", users)
        insert_many(
            cur, "INSERT INTO ratings (user_id, movie_id, rating, rated_at) VALUES (%s, %s, %s, %s)", ratings
        )
        insert_many(
            cur, "INSERT INTO tags (user_id, movie_id, tag, tagged_at) VALUES (%s, %s, %s, %s)", tags
        )
        conn.commit()

        cur.execute("ANALYZE TABLE movies, genres, movie_genres, users, ratings, tags")
        cur.fetchall()

        print_report(cur, skipped)
    except mysql.connector.Error as err:
        conn.rollback()
        sys.exit("Ошибка базы данных, загрузка отменена: {}".format(err))
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
