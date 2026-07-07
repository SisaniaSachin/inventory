// hash-existing-passwords.js
// Run this ONCE against your database to convert plaintext passwords to bcrypt hashes.
// Delete this file (or move it outside the deployed app) after running it.
//
// Usage:
//   npm install bcrypt mysql2
//   node hash-existing-passwords.js

const mysql = require('mysql2/promise');
const bcrypt = require('bcrypt');

async function migrate() {
  const db = await mysql.createConnection({
    host: '10.20.0.206',
    user: 'inv_user',
    password: 'StrongPassword@123',
    database: 'softwareinv',
  });

  const [users] = await db.query("SELECT id, password FROM users");

  let migrated = 0;
  let skipped = 0;

  for (const u of users) {
    // Skip rows that already look like a bcrypt hash ($2a$, $2b$, $2y$)
    if (/^\$2[aby]\$/.test(u.password)) {
      skipped++;
      continue;
    }
    const hash = await bcrypt.hash(u.password, 12);
    await db.query("UPDATE users SET password = ? WHERE id = ?", [hash, u.id]);
    console.log(`Migrated user id=${u.id}`);
    migrated++;
  }

  console.log(`Done. Migrated: ${migrated}, already hashed/skipped: ${skipped}`);
  await db.end();
}

migrate().catch(err => {
  console.error('Migration failed:', err);
  process.exit(1);
});
