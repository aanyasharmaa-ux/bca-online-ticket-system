-- Step 16: Sync concession bus pass columns and pass types with live TiDB Cloud schema.

ALTER TABLE pass_applications
    MODIFY COLUMN pass_type ENUM('monthly', 'quarterly', 'college_pass', 'himcard', 'women_card') NOT NULL;
ALTER TABLE pass_applications
    ADD COLUMN IF NOT EXISTS holder_category ENUM('general', 'senior_citizen') NOT NULL DEFAULT 'general';

ALTER TABLE bus_passes
    MODIFY COLUMN pass_type ENUM('monthly', 'quarterly', 'college_pass', 'himcard', 'women_card') NOT NULL;
ALTER TABLE bus_passes
    ADD COLUMN IF NOT EXISTS holder_category ENUM('general', 'senior_citizen') NOT NULL DEFAULT 'general';
ALTER TABLE bus_passes
    ADD COLUMN IF NOT EXISTS qr_token CHAR(64) NULL;
ALTER TABLE bus_passes
    ADD COLUMN IF NOT EXISTS concession_percent DECIMAL(5, 2) NOT NULL DEFAULT 0.00;
