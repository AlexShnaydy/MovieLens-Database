USE movielens;


-- ЗАПРОС 1. Средняя оценка и число оценок по жанрам.
SELECT g.name                 AS genre,
       COUNT(*)               AS ratings_count,
       ROUND(AVG(r.rating),2) AS avg_rating
FROM ratings r, movie_genres mg, genres g
WHERE r.movie_id  = mg.movie_id
  AND mg.genre_id = g.genre_id
GROUP BY g.genre_id, g.name
ORDER BY avg_rating DESC;

-- ЗАПРОС 2. Топ-10 фильмов по средней оценке (только фильмы, у которых не меньше 100 оценок).
SELECT m.title,
       m.release_year,
       COUNT(r.rating)        AS ratings_count,
       ROUND(AVG(r.rating),2) AS avg_rating
FROM movies m
JOIN ratings r ON r.movie_id = m.movie_id
GROUP BY m.movie_id, m.title, m.release_year
HAVING COUNT(r.rating) >= 100
ORDER BY avg_rating DESC, ratings_count DESC
LIMIT 10;

-- ЗАПРОС 3. Топ-3 фильма в каждом жанре (оценок не меньше 50).
WITH genre_movie_stats AS (
    SELECT g.name                 AS genre,
           m.title,
           COUNT(*)               AS ratings_count,
           ROUND(AVG(r.rating),2) AS avg_rating
    FROM genres g
    JOIN movie_genres mg ON mg.genre_id = g.genre_id
    JOIN movies m        ON m.movie_id  = mg.movie_id
    JOIN ratings r       ON r.movie_id  = m.movie_id
    GROUP BY g.genre_id, g.name, m.movie_id, m.title
    HAVING COUNT(*) >= 50
),
ranked AS (
    SELECT genre, title, ratings_count, avg_rating,
           RANK() OVER (PARTITION BY genre ORDER BY avg_rating DESC, ratings_count DESC) AS place
    FROM genre_movie_stats
)
SELECT genre, place, title, avg_rating, ratings_count
FROM ranked
WHERE place <= 3
ORDER BY genre, place;


-- ЗАПРОС 4. Средняя оценка фильмов по десятилетиям выпуска.
WITH movie_stats AS (
    SELECT m.movie_id,
           FLOOR(m.release_year / 10) * 10 AS decade,
           COUNT(*)                        AS ratings_count,
           AVG(r.rating)                   AS avg_rating
    FROM movies m
    JOIN ratings r ON r.movie_id = m.movie_id
    WHERE m.release_year IS NOT NULL
    GROUP BY m.movie_id, FLOOR(m.release_year / 10) * 10
)
SELECT decade,
       COUNT(*)                 AS movies_count,
       ROUND(AVG(avg_rating),2) AS avg_rating
FROM movie_stats
WHERE ratings_count >= 10
GROUP BY decade
ORDER BY decade;

-- ЗАПРОС 5. Динамика средней оценки по годам, в которые оценки ставились.
WITH yearly AS (
    SELECT YEAR(rated_at)         AS rating_year,
           COUNT(*)               AS ratings_count,
           ROUND(AVG(rating),3)   AS avg_rating
    FROM ratings
    GROUP BY YEAR(rated_at)
)
SELECT rating_year,
       ratings_count,
       avg_rating,
       LAG(avg_rating) OVER (ORDER BY rating_year)                         AS prev_year_avg,
       ROUND(avg_rating - LAG(avg_rating) OVER (ORDER BY rating_year), 3)  AS change_vs_prev_year
FROM yearly
ORDER BY rating_year;


-- ЗАПРОС 6. Топ-10 самых спорных фильмов (оценок не меньше 50).
SELECT m.title,
       COUNT(*)                   AS ratings_count,
       ROUND(AVG(r.rating),2)     AS avg_rating,
       ROUND(STDDEV_POP(r.rating),2) AS rating_stddev
FROM movies m
JOIN ratings r ON r.movie_id = m.movie_id
GROUP BY m.movie_id, m.title
HAVING COUNT(*) >= 50
ORDER BY rating_stddev DESC
LIMIT 10;


-- ЗАПРОС 7. Самые строгие среди активных пользователей (не меньше 100 оценок).
SELECT u.user_id,
       u.username,
       COUNT(*)               AS ratings_count,
       ROUND(AVG(r.rating),2) AS avg_rating
FROM users u
JOIN ratings r ON r.user_id = u.user_id
GROUP BY u.user_id, u.username
HAVING COUNT(*) >= 100
ORDER BY avg_rating ASC
LIMIT 10;

-- ЗАПРОС 8. Фильмы, которым поставил пять звёзд самый активный пользователь.
SELECT m.title,
       r.rating
FROM ratings r
JOIN movies m ON m.movie_id = r.movie_id
WHERE r.user_id = (
        SELECT user_id
        FROM ratings
        GROUP BY user_id
        ORDER BY COUNT(*) DESC, user_id
        LIMIT 1
      )
  AND r.rating = 5.0
ORDER BY m.title
LIMIT 20;

-- ЗАПРОС 9. Фильмы, которые пользователь №1 оценил выше, чем он оценивает в среднем.
SELECT m.title,
       r.rating
FROM ratings r
JOIN movies m ON m.movie_id = r.movie_id
WHERE r.user_id = 1
  AND r.rating > (SELECT AVG(rating) FROM ratings WHERE user_id = 1)
ORDER BY r.rating DESC, m.title
LIMIT 20;


-- ЗАПРОС 10. Фильмы, у которых нет ни одной оценки.
SELECT m.movie_id,
       m.title
FROM movies m
LEFT JOIN ratings r ON r.movie_id = m.movie_id
WHERE r.movie_id IS NULL
ORDER BY m.movie_id;

-- ЗАПРОС 11. Какие жанры есть у фильмов, ни разу не получивших тег, и сколько таких фильмов.
SELECT g.name                    AS genre,
       COUNT(DISTINCT m.movie_id) AS movies_without_tags
FROM genres g
JOIN movie_genres mg ON mg.genre_id = g.genre_id
JOIN movies m        ON m.movie_id  = mg.movie_id
LEFT JOIN tags t     ON t.movie_id  = m.movie_id
WHERE t.tag_id IS NULL
GROUP BY g.genre_id, g.name
ORDER BY movies_without_tags DESC;

-- ЗАПРОС 12. Десять самых частых тегов.
SELECT tag,
       COUNT(*)                  AS uses,
       COUNT(DISTINCT movie_id)  AS movies
FROM tags
GROUP BY tag
ORDER BY uses DESC, tag
LIMIT 10;


-- ЗАПРОС 13. Рекомендации для пользователя №1.
CALL sp_recommend_for_user(1, 50, 10);

-- Проверка триггера (root; транзакция с откатом).

START TRANSACTION;

SELECT user_id, movie_id, rating FROM ratings WHERE user_id = 1 AND movie_id = 1;

UPDATE ratings
SET rating = IF(rating = 5.0, 4.0, 5.0)
WHERE user_id = 1 AND movie_id = 1;

SELECT audit_id, user_id, movie_id, action, old_rating, new_rating, changed_by
FROM ratings_audit
ORDER BY audit_id DESC
LIMIT 3;

ROLLBACK;

-- Проверка индекса.

EXPLAIN SELECT AVG(rating) FROM ratings WHERE movie_id = 1;
