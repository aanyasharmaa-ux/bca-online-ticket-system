-- Step 8: Add phone number and block flag to the users table (TiDB Cloud bus_ticket).

ALTER TABLE users ADD COLUMN mobile VARCHAR(20) NULL;
ALTER TABLE users ADD COLUMN is_blocked BOOLEAN NOT NULL DEFAULT FALSE;