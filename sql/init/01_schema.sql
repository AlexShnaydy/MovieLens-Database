SET NAMES utf8mb4;
USE movielens;

CREATE TABLE movies (
    movie_id     INT UNSIGNED      NOT NULL,
    title        VARCHAR(255)      NOT NULL,
    release_year SMALLINT UNSIGNED NULL,
    PRIMARY KEY (movie_id),
    CONSTRAINT chk_movies_year CHECK (release_year IS NULL OR release_year BETWEEN 1870 AND 2100),
    INDEX idx_movies_title (title),
    INDEX idx_movies_year  (release_year)
) ENGINE = InnoDB COMMENT = 'Фильмы';

CREATE TABLE genres (
    genre_id SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
    name     VARCHAR(40)       NOT NULL,
    PRIMARY KEY (genre_id),
    UNIQUE KEY uq_genres_name (name)
) ENGINE = InnoDB COMMENT = 'Жанры';

CREATE TABLE movie_genres (
    movie_id INT UNSIGNED      NOT NULL,
    genre_id SMALLINT UNSIGNED NOT NULL,
    PRIMARY KEY (movie_id, genre_id),
    INDEX idx_movie_genres_genre (genre_id),
    CONSTRAINT fk_mg_movie FOREIGN KEY (movie_id) REFERENCES movies (movie_id) ON DELETE CASCADE,
    CONSTRAINT fk_mg_genre FOREIGN KEY (genre_id) REFERENCES genres (genre_id) ON DELETE RESTRICT
) ENGINE = InnoDB COMMENT = 'Жанры фильмов';

CREATE TABLE users (
    user_id    INT UNSIGNED NOT NULL AUTO_INCREMENT,
    username   VARCHAR(30)  NOT NULL,
    created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id),
    UNIQUE KEY uq_users_username (username),
    CONSTRAINT chk_users_username CHECK (CHAR_LENGTH(username) >= 3)
) ENGINE = InnoDB COMMENT = 'Пользователи';

CREATE TABLE ratings (
    user_id  INT UNSIGNED NOT NULL,
    movie_id INT UNSIGNED NOT NULL,
    rating   DECIMAL(2,1) NOT NULL,
    rated_at DATETIME     NOT NULL,
    PRIMARY KEY (user_id, movie_id),
    INDEX idx_ratings_movie_rating (movie_id, rating),
    INDEX idx_ratings_rated_at (rated_at),
    CONSTRAINT chk_ratings_value CHECK (rating IN (0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0)),
    CONSTRAINT fk_ratings_user  FOREIGN KEY (user_id)  REFERENCES users  (user_id)  ON DELETE CASCADE,
    CONSTRAINT fk_ratings_movie FOREIGN KEY (movie_id) REFERENCES movies (movie_id) ON DELETE RESTRICT
) ENGINE = InnoDB COMMENT = 'Оценки фильмов';

CREATE TABLE tags (
    tag_id    INT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id   INT UNSIGNED NOT NULL,
    movie_id  INT UNSIGNED NOT NULL,
    tag       VARCHAR(255) NOT NULL,
    tagged_at DATETIME     NOT NULL,
    PRIMARY KEY (tag_id),
    INDEX idx_tags_tag (tag),
    INDEX idx_tags_movie (movie_id),
    INDEX idx_tags_user (user_id),
    CONSTRAINT fk_tags_user  FOREIGN KEY (user_id)  REFERENCES users  (user_id)  ON DELETE CASCADE,
    CONSTRAINT fk_tags_movie FOREIGN KEY (movie_id) REFERENCES movies (movie_id) ON DELETE CASCADE
) ENGINE = InnoDB COMMENT = 'Теги к фильмам';

-- Журнал аудита без внешних ключей.
CREATE TABLE ratings_audit (
    audit_id   BIGINT UNSIGNED  NOT NULL AUTO_INCREMENT,
    user_id    INT UNSIGNED     NOT NULL,
    movie_id   INT UNSIGNED     NOT NULL,
    action     ENUM('UPDATE', 'DELETE') NOT NULL,
    old_rating DECIMAL(2,1)     NOT NULL,
    new_rating DECIMAL(2,1)     NULL,
    changed_at DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP,
    changed_by VARCHAR(100)     NOT NULL,
    PRIMARY KEY (audit_id),
    INDEX idx_audit_user_movie (user_id, movie_id)
) ENGINE = InnoDB COMMENT = 'Журнал изменений оценок';
