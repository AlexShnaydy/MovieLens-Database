SET NAMES utf8mb4;
USE movielens;

CREATE USER IF NOT EXISTS 'app_user'@'%' IDENTIFIED BY 'app_pass';
CREATE USER IF NOT EXISTS 'analyst'@'%'  IDENTIFIED BY 'analyst_pass';

GRANT SELECT ON movielens.* TO 'app_user'@'%';
GRANT INSERT, UPDATE, DELETE ON movielens.users   TO 'app_user'@'%';
GRANT INSERT, UPDATE, DELETE ON movielens.ratings TO 'app_user'@'%';
GRANT INSERT, UPDATE, DELETE ON movielens.tags    TO 'app_user'@'%';
GRANT EXECUTE ON PROCEDURE movielens.sp_recommend_for_user TO 'app_user'@'%';

GRANT SELECT ON movielens.* TO 'analyst'@'%';
GRANT EXECUTE ON PROCEDURE movielens.sp_recommend_for_user TO 'analyst'@'%';
