-- Step 1: Create the practice database and a dedicated MySQL user.
-- Replace <YOUR_PASSWORD> with the password you set in .env before running.

CREATE DATABASE IF NOT EXISTS my_smarttransit CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'mytransit'@'localhost' IDENTIFIED BY '<YOUR_PASSWORD>';
GRANT ALL PRIVILEGES ON my_smarttransit.* TO 'mytransit'@'localhost';
FLUSH PRIVILEGES;
