import re
import sys
from contextlib import contextmanager

import mysql.connector
from mysql.connector import errorcode

from config import APP_PASSWORD, APP_USER, DB_HOST, DB_NAME, DB_PORT

ALLOWED_RATINGS = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0)
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,30}$")
ER_SIGNAL_EXCEPTION = 1644


class ValidationError(Exception):
    """Ошибка входных данных."""


# Подключение и транзакции
def connect():
    return mysql.connector.connect(
        host=DB_HOST, port=DB_PORT, user=APP_USER, password=APP_PASSWORD, database=DB_NAME
    )


@contextmanager
def transaction(conn):
    cur = conn.cursor(buffered=True)
    try:
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


# Валидация входных данных
def validate_id(value, name):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValidationError("{} должен быть целым числом, получено: {!r}".format(name, value))
    if number <= 0:
        raise ValidationError("{} должен быть положительным, получено: {}".format(name, number))
    return number


def validate_rating(value):
    try:
        rating = float(value)
    except (TypeError, ValueError):
        raise ValidationError("Оценка должна быть числом, получено: {!r}".format(value))
    if rating not in ALLOWED_RATINGS:
        raise ValidationError(
            "Оценка должна быть от 0.5 до 5.0 с шагом 0.5, получено: {}".format(rating)
        )
    return rating


def validate_username(value):
    if not isinstance(value, str) or not USERNAME_RE.match(value):
        raise ValidationError(
            "Имя пользователя: от 3 до 30 символов, только латинские буквы, цифры и _; получено: {!r}".format(value)
        )
    return value


def validate_limit(value):
    limit = validate_id(value, "limit")
    if limit > 100:
        raise ValidationError("limit не может быть больше 100, получено: {}".format(limit))
    return limit


# CREATE
def create_user(conn, username):
    username = validate_username(username)
    try:
        with transaction(conn) as cur:
            cur.execute("INSERT INTO users (username) VALUES (%s)", (username,))
            return cur.lastrowid
    except mysql.connector.IntegrityError as err:
        if err.errno == errorcode.ER_DUP_ENTRY:
            raise ValidationError("Пользователь с именем '{}' уже существует".format(username))
        raise


def add_rating(conn, user_id, movie_id, rating):
    user_id = validate_id(user_id, "user_id")
    movie_id = validate_id(movie_id, "movie_id")
    rating = validate_rating(rating)
    try:
        with transaction(conn) as cur:
            cur.execute("SELECT 1 FROM users WHERE user_id = %s", (user_id,))
            if cur.fetchone() is None:
                raise ValidationError("Пользователь {} не найден".format(user_id))
            cur.execute("SELECT 1 FROM movies WHERE movie_id = %s", (movie_id,))
            if cur.fetchone() is None:
                raise ValidationError("Фильм {} не найден".format(movie_id))
            cur.execute(
                "INSERT INTO ratings (user_id, movie_id, rating, rated_at) "
                "VALUES (%s, %s, %s, UTC_TIMESTAMP())",
                (user_id, movie_id, rating),
            )
    except mysql.connector.IntegrityError as err:
        if err.errno == errorcode.ER_DUP_ENTRY:
            raise ValidationError(
                "Пользователь {} уже оценил фильм {}: чтобы изменить оценку, используйте update_rating".format(
                    user_id, movie_id
                )
            )
        raise


# READ
def find_movies(conn, title_prefix, limit=5):
    if not isinstance(title_prefix, str) or not title_prefix.strip():
        raise ValidationError("Строка поиска не может быть пустой")
    if len(title_prefix) > 100:
        raise ValidationError("Строка поиска слишком длинная (максимум 100 символов)")
    limit = validate_limit(limit)
    escaped = title_prefix.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    with transaction(conn) as cur:
        cur.execute(
            "SELECT movie_id, title, release_year FROM movies WHERE title LIKE %s ORDER BY title LIMIT %s",
            (escaped + "%", limit),
        )
        return cur.fetchall()


def get_user_ratings(conn, user_id, limit=10):
    user_id = validate_id(user_id, "user_id")
    limit = validate_limit(limit)
    with transaction(conn) as cur:
        cur.execute(
            "SELECT m.movie_id, m.title, r.rating, r.rated_at "
            "FROM ratings r JOIN movies m ON m.movie_id = r.movie_id "
            "WHERE r.user_id = %s ORDER BY r.rated_at DESC LIMIT %s",
            (user_id, limit),
        )
        return cur.fetchall()


def get_audit(conn, user_id):
    user_id = validate_id(user_id, "user_id")
    with transaction(conn) as cur:
        cur.execute(
            "SELECT action, movie_id, old_rating, new_rating, changed_by "
            "FROM ratings_audit WHERE user_id = %s ORDER BY audit_id",
            (user_id,),
        )
        return cur.fetchall()


def recommend(conn, user_id, min_ratings=50, limit=5):
    user_id = validate_id(user_id, "user_id")
    min_ratings = validate_id(min_ratings, "min_ratings")
    limit = validate_limit(limit)
    cur = conn.cursor()
    try:
        cur.callproc("sp_recommend_for_user", (user_id, min_ratings, limit))
        rows = []
        for result in cur.stored_results():
            rows.extend(result.fetchall())
        return rows
    except mysql.connector.DatabaseError as err:
        if err.errno == ER_SIGNAL_EXCEPTION:
            raise ValidationError("Рекомендации недоступны: {}".format(err.msg))
        raise
    finally:
        cur.close()


def find_user_id(conn, username):
    with transaction(conn) as cur:
        cur.execute("SELECT user_id FROM users WHERE username = %s", (username,))
        row = cur.fetchone()
        return row[0] if row else None


# UPDATE
def update_rating(conn, user_id, movie_id, new_rating):
    user_id = validate_id(user_id, "user_id")
    movie_id = validate_id(movie_id, "movie_id")
    new_rating = validate_rating(new_rating)
    with transaction(conn) as cur:
        cur.execute(
            "SELECT rating FROM ratings WHERE user_id = %s AND movie_id = %s", (user_id, movie_id)
        )
        row = cur.fetchone()
        if row is None:
            raise ValidationError(
                "Оценки пользователя {} для фильма {} нет: сначала добавьте её через add_rating".format(
                    user_id, movie_id
                )
            )
        old_rating = float(row[0])
        if old_rating == new_rating:
            raise ValidationError("Оценка уже равна {}: менять нечего".format(new_rating))
        cur.execute(
            "UPDATE ratings SET rating = %s WHERE user_id = %s AND movie_id = %s",
            (new_rating, user_id, movie_id),
        )
        return old_rating, new_rating


# DELETE
def delete_rating(conn, user_id, movie_id):
    user_id = validate_id(user_id, "user_id")
    movie_id = validate_id(movie_id, "movie_id")
    with transaction(conn) as cur:
        cur.execute(
            "SELECT 1 FROM ratings WHERE user_id = %s AND movie_id = %s", (user_id, movie_id)
        )
        if cur.fetchone() is None:
            raise ValidationError("Оценка пользователя {} для фильма {} не найдена".format(user_id, movie_id))
        cur.execute("DELETE FROM ratings WHERE user_id = %s AND movie_id = %s", (user_id, movie_id))


def delete_user(conn, user_id):
    user_id = validate_id(user_id, "user_id")
    with transaction(conn) as cur:
        cur.execute("SELECT 1 FROM users WHERE user_id = %s", (user_id,))
        if cur.fetchone() is None:
            raise ValidationError("Пользователь {} не найден".format(user_id))
        cur.execute("DELETE FROM users WHERE user_id = %s", (user_id,))


# Демонстрация
def section(title):
    print("\n{}".format(title))


def attempt(description, func, *args):
    try:
        result = func(*args)
        print("  OK: {}".format(description))
        return result
    except ValidationError as err:
        print("  Ошибка: {}: {}".format(description, err))
        return None


def print_audit(conn, user_id):
    rows = get_audit(conn, user_id)
    if not rows:
        print("  журнал пуст")
    for action, movie_id, old, new, who in rows:
        print("  журнал: {} фильма {}: {} -> {} (кто: {})".format(action, movie_id, old, new, who))


def demo():
    conn = connect()
    try:
        demo_username = "demo_student"
        leftover = find_user_id(conn, demo_username)
        if leftover:
            delete_user(conn, leftover)

        section("CREATE: пользователь")
        user_id = attempt("создать пользователя", create_user, conn, demo_username)
        print("  новый user_id =", user_id)
        attempt("создать пользователя с тем же именем", create_user, conn, demo_username)
        attempt("создать пользователя с именем 'ab'", create_user, conn, "ab")
        attempt("создать пользователя с именем 'bad name!'", create_user, conn, "bad name!")

        section("READ: поиск фильма по началу названия")
        movies = find_movies(conn, "Toy Story", 3)
        if not movies:
            sys.exit("Фильм 'Toy Story' не найден: загружены ли данные (python3 import_data.py)?")
        for movie_id, title, year in movies:
            print("  {}: {} ({})".format(movie_id, title, year))
        movie_id = movies[0][0]

        section("CREATE: оценки, в том числе некорректные")
        attempt("добавить оценку 4.5", add_rating, conn, user_id, movie_id, 4.5)
        attempt("добавить оценку того же фильма ещё раз", add_rating, conn, user_id, movie_id, 3.0)
        attempt("оценка 7 (вне диапазона)", add_rating, conn, user_id, movie_id, 7)
        attempt("оценка 4.3 (не кратна 0.5)", add_rating, conn, user_id, movie_id, 4.3)
        attempt("оценка 'отлично' (не число)", add_rating, conn, user_id, movie_id, "отлично")
        attempt("несуществующий фильм", add_rating, conn, user_id, 999999999, 4.0)
        attempt("несуществующий пользователь", add_rating, conn, 999999999, movie_id, 4.0)

        section("READ: оценки пользователя")
        for mid, title, rating, rated_at in get_user_ratings(conn, user_id):
            print("  {}: {} -> {} ({})".format(mid, title, rating, rated_at))

        section("UPDATE: изменение оценки")
        changed = attempt("изменить оценку на 3.0", update_rating, conn, user_id, movie_id, 3.0)
        if changed:
            print("  было {} -> стало {}".format(*changed))
        attempt("изменить оценку на то же значение", update_rating, conn, user_id, movie_id, 3.0)
        attempt("изменить оценку фильма, которого пользователь не оценивал", update_rating, conn, user_id, 2, 4.0)
        print_audit(conn, user_id)

        section("DELETE: удаление оценки и пользователя")
        attempt("удалить оценку", delete_rating, conn, user_id, movie_id)
        attempt("удалить ту же оценку повторно", delete_rating, conn, user_id, movie_id)
        print_audit(conn, user_id)
        attempt("удалить пользователя", delete_user, conn, user_id)
        attempt("удалить пользователя повторно", delete_user, conn, user_id)

        section("Хранимая процедура: рекомендации для пользователя 1")
        recs = attempt("рекомендации", recommend, conn, 1, 50, 5)
        for movie_id, title, year, count, avg in recs or []:
            print("  {} ({}), средняя {}, оценок {}".format(title, year, avg, count))
        attempt("рекомендации для несуществующего пользователя", recommend, conn, 999999999, 50, 5)
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        demo()
    except mysql.connector.Error as err:
        sys.exit(
            "Ошибка подключения или базы данных: {}\n"
            "Проверь, что контейнер запущен (docker compose ps) и данные загружены.".format(err)
        )
