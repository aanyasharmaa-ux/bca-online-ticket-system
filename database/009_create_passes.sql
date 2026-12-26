-- Step 11: Bus pass applications and active passes (TiDB Cloud bus_ticket).
-- Supports monthly, quarterly, college_pass, and green_card.

CREATE TABLE IF NOT EXISTS pass_applications (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    pass_type ENUM('monthly', 'quarterly', 'college_pass', 'green_card') NOT NULL,
    route_id INT NULL,
    institution VARCHAR(150) NULL,
    id_number VARCHAR(50) NULL,
    status ENUM('pending', 'approved', 'rejected') NOT NULL DEFAULT 'pending',
    admin_note VARCHAR(200) NULL,
    reviewed_by INT NULL,
    reviewed_at DATETIME NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_pass_apps_status (status),
    FOREIGN KEY (user_id) REFERENCES users(id),
    FOREIGN KEY (route_id) REFERENCES routes(id),
    FOREIGN KEY (reviewed_by) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS bus_passes (
    id INT AUTO_INCREMENT PRIMARY KEY,
    pass_code VARCHAR(20) NOT NULL UNIQUE,
    application_id INT NOT NULL UNIQUE,
    user_id INT NOT NULL,
    pass_type ENUM('monthly', 'quarterly', 'college_pass', 'green_card') NOT NULL,
    route_id INT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NOT NULL,
    status ENUM('active', 'revoked') NOT NULL DEFAULT 'active',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_bus_passes_user (user_id),
    FOREIGN KEY (application_id) REFERENCES pass_applications(id),
    FOREIGN KEY (user_id) REFERENCES users(id),
    FOREIGN KEY (route_id) REFERENCES routes(id)
);