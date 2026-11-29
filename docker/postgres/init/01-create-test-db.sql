-- Runs once, on the first start of an empty data volume.
-- pytest uses this database (TEST_DATABASE_URL) so tests never touch dev data.
CREATE DATABASE vidyaledger_test;
