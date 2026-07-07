CREATE USER 'inv_user'@'%' IDENTIFIED BY 'StrongPassword@123';
GRANT ALL PRIVILEGES ON invantory.* TO 'inv_user'@'%';
FLUSH PRIVILEGES;
GRANT ALL PRIVILEGES ON softwareinv.* TO 'inv_user'@'%';
FLUSH PRIVILEGES;

<!-- CREATE USER 'inv_user'@'localhost' IDENTIFIED BY 'StrongPassword@123';
GRANT ALL PRIVILEGES ON invantory.* TO 'inv_user'@'localhost';
FLUSH PRIVILEGES;

GRANT ALL PRIVILEGES ON softwareinv.* TO 'inv_user'@'%';
FLUSH PRIVILEGES; -->

-- Users
CREATE TABLE users (
  id       INT AUTO_INCREMENT PRIMARY KEY,
  name     VARCHAR(100)  NOT NULL,
  email    VARCHAR(150)  NOT NULL UNIQUE,
  password VARCHAR(255)  NOT NULL
);

-- Settings
CREATE TABLE settings (
  id                   INT AUTO_INCREMENT PRIMARY KEY,
  agent_version        VARCHAR(20)  NOT NULL DEFAULT '1.0.0',
  check_interval       INT          NOT NULL DEFAULT 60,
  linux_agent_version  VARCHAR(20)           DEFAULT '1.0.0',
  linux_check_interval INT                   DEFAULT 60
);

INSERT INTO settings (id, agent_version, check_interval) VALUES (1, '1.0.0', 60);

-- Machines
CREATE TABLE machines (
  id              INT AUTO_INCREMENT PRIMARY KEY,
  machine_uuid    VARCHAR(100) UNIQUE,
  hostname        VARCHAR(150) NOT NULL,
  ip_address      VARCHAR(45),
  os              VARCHAR(150),
  ram             VARCHAR(50),
  disk            VARCHAR(50),
  last_seen       DATETIME,
  first_seen      DATETIME,
  is_new          TINYINT(1)   DEFAULT 1,
  hw_changed      TINYINT(1)   DEFAULT 0,
  c_used_gb       FLOAT,
  c_total_gb      FLOAT,
  d_used_gb       FLOAT,
  d_total_gb      FLOAT,
  disk_serial     VARCHAR(100),
  logged_in_users JSON,
  network_info    JSON,
  all_disks       JSON,
  cpu_info        JSON,
  gpu_info        JSON
);

-- Software
CREATE TABLE software (
  id           INT AUTO_INCREMENT PRIMARY KEY,
  machine_id   INT          NOT NULL,
  name         VARCHAR(255) NOT NULL,
  version      VARCHAR(100),
  publisher    VARCHAR(255),
  hash         VARCHAR(255),
  install_date VARCHAR(50),
  FOREIGN KEY (machine_id) REFERENCES machines(id) ON DELETE CASCADE
);

-- Hardware History
CREATE TABLE hardware_history (
  id          INT AUTO_INCREMENT PRIMARY KEY,
  machine_id  INT      NOT NULL,
  change_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  ram         VARCHAR(50),
  disk        VARCHAR(50),
  disk_serial VARCHAR(100),
  FOREIGN KEY (machine_id) REFERENCES machines(id) ON DELETE CASCADE
);

-- Software Groups (canonical name mapping)
CREATE TABLE software_groups (
  id             INT AUTO_INCREMENT PRIMARY KEY,
  canonical_name VARCHAR(255) NOT NULL,
  member_name    VARCHAR(255) NOT NULL,
  UNIQUE KEY uq_member (member_name)
);

-- Software Licenses
CREATE TABLE software_licenses (
  id               INT AUTO_INCREMENT PRIMARY KEY,
  software_name    VARCHAR(255) NOT NULL,
  version          VARCHAR(100)          DEFAULT '—',
  purchased_count  INT          NOT NULL DEFAULT 0,
  notes            TEXT,
  updated_at       DATETIME              DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

CREATE TABLE fav_lists (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  name VARCHAR(100) NOT NULL,
  created_at DATETIME DEFAULT NOW(),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE fav_list_members (
  id INT AUTO_INCREMENT PRIMARY KEY,
  fav_list_id INT NOT NULL,
  software_name VARCHAR(255) NOT NULL,
  UNIQUE KEY unique_member (fav_list_id, software_name),
  FOREIGN KEY (fav_list_id) REFERENCES fav_lists(id) ON DELETE CASCADE
);

ALTER TABLE machines
  ADD COLUMN bitlocker_info JSON NULL
  AFTER gpu_info;


  ALTER TABLE hardware_history
  ADD COLUMN cpu_info        JSON NULL AFTER disk_serial,
  ADD COLUMN gpu_info        JSON NULL AFTER cpu_info,
  ADD COLUMN network_info    JSON NULL AFTER gpu_info,
  ADD COLUMN all_disks       JSON NULL AFTER network_info,
  ADD COLUMN bitlocker_info  JSON NULL AFTER all_disks;
 