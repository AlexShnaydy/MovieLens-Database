SET NAMES utf8mb4;
USE movielens;

DELIMITER $$

-- Каскадное удаление не вызывает триггеры в MySQL.
CREATE TRIGGER trg_ratings_after_update
AFTER UPDATE ON ratings
FOR EACH ROW
BEGIN
    IF OLD.rating <> NEW.rating THEN
        INSERT INTO ratings_audit (user_id, movie_id, action, old_rating, new_rating, changed_by)
        VALUES (OLD.user_id, OLD.movie_id, 'UPDATE', OLD.rating, NEW.rating, USER());
    END IF;
END$$

CREATE TRIGGER trg_ratings_after_delete
AFTER DELETE ON ratings
FOR EACH ROW
BEGIN
    INSERT INTO ratings_audit (user_id, movie_id, action, old_rating, new_rating, changed_by)
    VALUES (OLD.user_id, OLD.movie_id, 'DELETE', OLD.rating, NULL, USER());
END$$

CREATE PROCEDURE sp_recommend_for_user(
    IN p_user_id     INT UNSIGNED,
    IN p_min_ratings INT,
    IN p_limit       INT
)
BEGIN
    DECLARE v_genre_id SMALLINT UNSIGNED;

    IF p_min_ratings IS NULL OR p_min_ratings < 1 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'p_min_ratings должен быть не меньше 1';
    END IF;
    IF p_limit IS NULL OR p_limit < 1 OR p_limit > 100 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'p_limit должен быть от 1 до 100';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM users WHERE user_id = p_user_id) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Пользователь не найден';
    END IF;

    SET v_genre_id = (
        SELECT mg.genre_id
        FROM ratings r
        JOIN movie_genres mg ON mg.movie_id = r.movie_id
        WHERE r.user_id = p_user_id
          AND r.rating >= 4.0
        GROUP BY mg.genre_id
        ORDER BY COUNT(*) DESC, mg.genre_id
        LIMIT 1
    );

    IF v_genre_id IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'У пользователя нет оценок 4.0 и выше: рекомендовать не на что';
    END IF;

    SELECT m.movie_id,
           m.title,
           m.release_year,
           COUNT(*)               AS ratings_count,
           ROUND(AVG(r.rating),2) AS avg_rating
    FROM movies m
    JOIN movie_genres mg ON mg.movie_id = m.movie_id AND mg.genre_id = v_genre_id
    JOIN ratings r       ON r.movie_id  = m.movie_id
    WHERE m.movie_id NOT IN (SELECT movie_id FROM ratings WHERE user_id = p_user_id)
    GROUP BY m.movie_id, m.title, m.release_year
    HAVING COUNT(*) >= p_min_ratings
    ORDER BY avg_rating DESC, ratings_count DESC
    LIMIT p_limit;
END$$

DELIMITER ;
