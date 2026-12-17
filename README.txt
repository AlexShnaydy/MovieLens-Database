MovieLens — анализ оценок и рекомендации фильмов

Стек: MySQL 8.4, Python 3.9+, Docker Compose.

Запуск (из корневой папки проекта):

    docker compose up -d
    docker compose ps
    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt

После появления статуса healthy:

    python import_data.py
    python crud.py

Импорт выполняется один раз. Параметр --reset очищает данные и журнал аудита.
На Windows: python -m venv .venv, затем .venv\Scripts\activate.bat (cmd).

SQL: sql/queries.sql. Для проверки триггера необходим root.
Подключение: 127.0.0.1:3307, база movielens.
Учётные записи (локальные учебные пароли):
    root / root_pass
    app_user / app_pass
    analyst / analyst_pass

Jupyter Notebook (необязательно):
    python -m pip install notebook
    python -m notebook
Открыть MovieLens.ipynb. Ячейку импорта запускать только для пустой базы.

Остановка: docker compose stop
Повторный запуск: docker compose up -d

Данные: MovieLens ml-latest-small, GroupLens Research.
Описание и условия использования: data/README.txt.
https://grouplens.org/datasets/movielens/
Harper, F. M., Konstan, J. A. (2015). The MovieLens Datasets: History and Context.
https://doi.org/10.1145/2827872
