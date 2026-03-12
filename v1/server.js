const express = require('express');
const mysql = require('mysql2/promise');
const multer = require('multer');
const fs = require('fs');
const path = require('path');
const session = require('express-session');

const app = express();

/* ================= STORAGE CONFIG (Must be above 'upload') ================= */
const storage = multer.diskStorage({
  destination: (req, file, cb) => {
    const dir = './agent/';
    if (!fs.existsSync(dir)) fs.mkdirSync(dir); // Create folder if missing
    cb(null, dir);
  },
  filename: (req, file, cb) => {
    cb(null, 'agent.exe'); // Overwrites old file
  }
});
const upload = multer({ storage: storage }); 
/* ================= BASIC MIDDLEWARE ================= */
app.use(express.json());
app.use(express.urlencoded({ extended: true }));

app.set('view engine', 'ejs');
app.set('views', path.join(__dirname, 'views'));
app.use(express.static('public'));
//1hr session logout time
app.use(session({
  secret: 'inventory-secret-key',
  resave: false,
  saveUninitialized: false,
  cookie: { maxAge: 60 * 60 * 1000 } //60 seconds × 60 minutes × 1000 ms = 3,600,000 ms

}));

/* ================= DB ================= */
const db = mysql.createPool({
  host: '192.168.6.189',
  user: 'inv_user',
  password: 'StrongPassword@123',
  database: 'invantory',
  waitForConnections: true,
  connectionLimit: 10
});

/* ================= AUTH MIDDLEWARE ================= */
function isAuthenticated(req, res, next) {
  if (req.session.user) return next();
  res.redirect('/login');
}

/* ================= VERSION COMPARE ================= */
function compareVersions(v1, v2) {
  const a = (v1 || '').split('.').map(n => parseInt(n) || 0);
  const b = (v2 || '').split('.').map(n => parseInt(n) || 0);
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    if ((a[i] || 0) > (b[i] || 0)) return 1;
    if ((a[i] || 0) < (b[i] || 0)) return -1;
  }
  return 0;
}

/* ================= LOGIN ================= */
app.get('/login', (req, res) => {
  res.render('login', { error: null });
});

app.post('/login', async (req, res) => {
  const { email, password } = req.body;

  const [[user]] = await db.query(
    "SELECT * FROM users WHERE email = ?",
    [email]
  );

  if (!user || user.password !== password) {
    return res.render('login', { error: 'Invalid credentials' });
  }

  req.session.user = {
    id: user.id,
    name: user.name,
    email: user.email
  };

  res.redirect('/dashboard');
});

app.get('/logout', (req, res) => {
  req.session.destroy(() => res.redirect('/login'));
});

/* ================= ROOT ================= */
app.get('/', (req, res) => {
  if (!req.session.user) return res.redirect('/login');
  res.redirect('/dashboard');
});

/* ================= DASHBOARD ================= */
app.get('/dashboard', isAuthenticated, async (req, res) => {
  const [machines] = await db.query(
    "SELECT * FROM machines ORDER BY last_seen DESC"
  );
  const [[settings]] = await db.query(
    "SELECT * FROM settings WHERE id = 1"
  );

  res.render('machines', {
    machines,
    currentVersion: settings.agent_version,
    currentInterval: settings.check_interval
  });
});

/* ================= MACHINE SOFTWARE ================= */
app.get('/machine/:id', isAuthenticated, async (req, res) => {
  const machineId = req.params.id;

  const [[machine]] = await db.query(
    "SELECT hostname FROM machines WHERE id = ?",
    [machineId]
  );

  const [software] = await db.query(
    "SELECT name, version, publisher FROM software WHERE machine_id=? ORDER BY name",
    [machineId]
  );

  const [allSoftware] = await db.query(
    "SELECT name, version FROM software"
  );

  const latestMap = {};
  allSoftware.forEach(s => {
    const key = s.name.toLowerCase();
    if (!latestMap[key] || compareVersions(s.version, latestMap[key]) > 0) {
      latestMap[key] = s.version;
    }
  });

  software.forEach(s => {
    s.latest = latestMap[s.name.toLowerCase()] || s.version;
    s.status = compareVersions(s.version, s.latest) >= 0 ? 'LATEST' : 'OUTDATED';
  });

  res.render('software', { machine, software });
});

/* ================= HARDWARE HISTORY ================= */
app.get('/machine/:id/history', isAuthenticated, async (req, res) => {
  const machineId = req.params.id;

  const [[machine]] = await db.query(
    "SELECT hostname, ip_address, os, ram, disk, last_seen FROM machines WHERE id = ?",
    [machineId]
  );

  const [history] = await db.query(
    "SELECT * FROM hardware_history WHERE machine_id=? ORDER BY change_date DESC",
    [machineId]
  );

  res.render('hw_history', { machine, history });
});
/* ================= HARDWARE Logs ================= */
app.get('/hardware-logs', async (req, res) => {
    try {
        const [logs] = await db.query(`
            SELECT 
                h.*, 
                m.hostname, 
                m.ip_address,
                DATE_FORMAT(h.change_date, '%Y-%m-%d %H:%i') as formatted_date
            FROM hardware_history h
            JOIN machines m ON h.machine_id = m.id
            ORDER BY h.change_date DESC
        `);

        res.render('hardware_logs', { logs });
    } catch (err) {
        console.error(err);
        res.status(500).send("Error fetching logs");
    }
});
/* ================= ADMIN ================= */
app.get('/admin', isAuthenticated, async (req, res) => {
  const [[settings]] = await db.query(
    "SELECT agent_version, check_interval FROM settings WHERE id = 1"
  );

  res.render('admin', {
    currentVersion: settings.agent_version,
    currentInterval: settings.check_interval
  });
});

/* ================= AGENT VERSION (PUBLIC) ================= */
app.get('/agent/version', async (req, res) => {
  const [[config]] = await db.query("SELECT * FROM settings WHERE id = 1");

  res.json({
    version: config.agent_version,
    url: `${req.protocol}://${req.get('host')}/agent/download`,
    check_interval: config.check_interval
  });
});
/* ================= Agent intervals================= */
app.use(express.urlencoded({ extended: true })); // ⚠️ IMPORTANT: Needed to read form data
app.post('/admin/set-interval', async (req, res) => {
    const { seconds } = req.body;
    await db.query("UPDATE settings SET check_interval = ? WHERE id = 1", [parseInt(seconds)]);
    res.redirect('/admin');
});
/* ============ UPLOAD & PUSH ROUTE ============ */
app.post('/admin/push-update', upload.single('agentFile'), async (req, res) => {
    if (!req.file) return res.status(400).send('No file uploaded.');

    // Logic to increment version string (e.g., 1.0.0 -> 1.0.1)
    const [[config]] = await db.query("SELECT agent_version FROM settings WHERE id = 1");
    let parts = config.agent_version.split('.').map(Number);
    parts[2] += 1;
    const newVersion = parts.join('.');

    await db.query("UPDATE settings SET agent_version = ? WHERE id = 1", [newVersion]);
    res.redirect('/admin');
});
/* ================= AGENT DOWNLOAD (PUBLIC) ================= */
app.get('/agent/download', (req, res) => {
  res.download('./agent/agent.exe', 'agent.exe');
});

/* ================= AGENT REPORT (PUBLIC) ================= */
app.post('/agent/report', async (req, res) => {
  const { hostname, ip, os, ram, disk, software } = req.body;

  if (!hostname || !software) {
    return res.status(400).json({ error: 'Invalid payload' });
  }

  const conn = await db.getConnection();
  try {
    await conn.beginTransaction();

    const [existing] = await conn.query(
      "SELECT id, ram, disk FROM machines WHERE hostname=?",
      [hostname]
    );

    let machineId;
    if (existing.length) {
      machineId = existing[0].id;
    }

    await conn.query(
      `INSERT INTO machines (hostname, ip_address, os, ram, disk, last_seen)
       VALUES (?, ?, ?, ?, ?, NOW())
       ON DUPLICATE KEY UPDATE
       ip_address=VALUES(ip_address),
       os=VALUES(os),
       ram=VALUES(ram),
       disk=VALUES(disk),
       last_seen=NOW()`,
      [hostname, ip, os, ram, disk]
    );

    if (!machineId) {
      const [[m]] = await conn.query(
        "SELECT id FROM machines WHERE hostname=?",
        [hostname]
      );
      machineId = m.id;
    }

    await conn.query("DELETE FROM software WHERE machine_id=?", [machineId]);

    if (software.length) {
      const values = software.map(s => [
        machineId, s.name, s.version, s.publisher, s.hash
      ]);

      await conn.query(
        "INSERT INTO software (machine_id, name, version, publisher, hash) VALUES ?",
        [values]
      );
    }

    await conn.commit();
    res.json({ status: 'ok' });

  } catch (err) {
    await conn.rollback();
    res.status(500).json({ error: err.message });
  } finally {
    conn.release();
  }
});

/* ================= START ================= */
app.listen(3000, '0.0.0.0', () => {
  console.log('✅ Inventory server running on port 3000');
});
