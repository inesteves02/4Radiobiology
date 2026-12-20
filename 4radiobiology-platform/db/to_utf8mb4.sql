-- Convert db_4radbl from latin1 to utf8mb4 (run on LOCAL and on PRODUCTION).
--
-- Why: every table except `glossary` was created CHARSET=latin1, but the data is
-- scientific text. The pipeline import (scripts/bddDistance.py reading
-- data/DB.xlsx) carries ~600 cells with characters latin1 cannot store: en
-- dashes in journal references ("Phys. Med. Biol. 47 (2002) 2471-2494" is
-- written with an en dash), the greek letters of the models (alpha, beta, delta,
-- mu), and the comparison signs of the endpoint grades (>= , <=). On a latin1
-- column that data does not degrade quietly, it stops the import outright:
--
--   strict sql_mode : ERROR 1366 Incorrect string value: '\xE2\x89\xA5 2'
--                     for column `ref_endpoint`.`nameEndpoint`
--   lax sql_mode    : ERROR 1267 Illegal mix of collations
--                     (latin1_swedish_ci,IMPLICIT) and (utf8mb4_general_ci,COERCIBLE)
--                     on  SELECT idEndpoint ... WHERE nameEndpoint = 'TD >= 2'
--
-- The import is one transaction, so it rolls back and the database is left
-- untouched -- but it cannot finish until the columns can hold the text.
-- web/more_details.php already matches a literal ">=" in the Grade values, so
-- utf8mb4 is what the site expects to find there.
--
-- CONVERT TO CHARACTER SET rewrites each CHAR/VARCHAR/TEXT column and transcodes
-- the bytes it already holds; the values are unchanged. Every table is
-- ROW_FORMAT=Dynamic and the only index on a text column is `glossary`.`term`
-- (varchar(250) = 1000 bytes under utf8mb4, well inside the 3072-byte limit), so
-- no index needs shortening.
--
-- The collation is utf8mb4_general_ci for every column, including the ten
-- columns production had already widened to utf8mb4_uca1400_ai_ci
-- (reference_pub.*, ref_endpoint.severity/scoringCriteria,
-- followup.endpointDescription). One collation per database is deliberate:
-- comparing a uca1400 column against a general_ci one is what raises the 1267
-- above. It also keeps production loadable on the local MariaDB 10.4, which does
-- not know the uca1400 collations at all.
--
-- Usage (local):
--   C:\xampp\mysql\bin\mysql.exe -u root -proot db_4radbl < db/to_utf8mb4.sql
-- Usage (production, FCUL VPN, after taking a dump):
--   C:\xampp\mysql\bin\mysql.exe -h <prod-host> -u <prod-user> -p db_4radbl < db/to_utf8mb4.sql
--
-- Re-running is harmless: converting a table that is already utf8mb4 is a no-op.

SET FOREIGN_KEY_CHECKS = 0;

ALTER TABLE `clinicalresponsedata`   CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `dosedistribution`       CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `followup`               CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `glossary`               CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `institutioninformation` CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `patientgroup`           CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `prescription`           CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `ref_dosealgorithm`      CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `ref_endpoint`           CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `ref_exams`              CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `ref_imaging`            CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `ref_modality`           CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `ref_model`              CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `ref_planningsystem`     CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `ref_structure`          CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `ref_technique`          CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `ref_tumor`              CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `reference_pub`          CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `structure`              CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `studiedmodel`           CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `treatmentplan`          CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
ALTER TABLE `tumor`                  CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;

-- the database default, so tables created later (and CREATE TABLE statements that
-- do not name a charset) start out utf8mb4 too
ALTER DATABASE `db_4radbl` CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;

SET FOREIGN_KEY_CHECKS = 1;
