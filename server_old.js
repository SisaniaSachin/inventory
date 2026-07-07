// Server.js
const express = require('express');
const mysql = require('mysql2/promise');
const multer = require('multer');
const fs = require('fs');
const path = require('path');
const session = require('express-session');
const zlib = require('zlib');

const app = express();

/* ================= STORAGE CONFIG — WINDOWS agent.exe ================= */
const storage = multer.diskStorage({
  destination: (req, file, cb) => {
    const dir = './agent/';
    if (!fs.existsSync(dir)) fs.mkdirSync(dir);
    cb(null, dir);
  },
  filename: (req, file, cb) => {
    cb(null, 'agent.exe');
  }
});
const upload = multer({ storage });

/* ================= STORAGE CONFIG — LINUX agent.py ================= */
const storageLinux = multer.diskStorage({
  destination: (req, file, cb) => {
    const dir = './agent_linux/';
    if (!fs.existsSync(dir)) fs.mkdirSync(dir);
    cb(null, dir);
  },
  filename: (req, file, cb) => {
    cb(null, 'agent.py');   // always overwrites
  }
});
const uploadLinux = multer({ storage: storageLinux });

/* ================= BASIC MIDDLEWARE ================= */
const compression = require('compression');
app.use(compression());
app.use(express.json({ limit: '50mb' }));
app.use(express.urlencoded({ extended: true }));

app.set('view engine', 'ejs');
app.set('views', path.join(__dirname, 'views'));
app.use(express.static('public'));

app.use(session({
  secret: 'inventory-secret-key',
  resave: false,
  saveUninitialized: false,
  rolling: true, 
  cookie: { maxAge: 60 * 60 * 1000 }
}));

/* ================= DB ================= */
const db = mysql.createPool({
  host: '10.20.0.206',
  user: 'inv_user',
  password: 'StrongPassword@123',
  database: 'softwareinv',
  waitForConnections: true,
  connectTimeout: 20000,          // Time out after 20 seconds instead of defaulting
  waitForConnections: true,
  connectionLimit: 10,
  queueLimit: 0
});

/* ================= AUTH MIDDLEWARE ================= */
function isAuthenticated(req, res, next) {
  if (req.session.user) return next();
  res.redirect('/login');
}

/* ================= INSTALLER DOWNLOAD ================= */
app.get('/download', isAuthenticated, (req, res) => {
  const filePath = path.join(__dirname, 'do_not_touch_system', 'AgentInstaller.msi');
  if (!fs.existsSync(filePath)) return res.status(404).send("Installer not found");
  res.download(filePath, 'AgentInstaller.msi');
});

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

/* ================= PUBLIC INSTALLER DOWNLOADS ================= */
const INSTALLER_DIR = path.join(__dirname, 'installer');

app.get('/installer/download/windows', (req, res) => {
  const file = path.join(INSTALLER_DIR, 'AgentInstaller.msi');
  if (!fs.existsSync(file)) return res.status(404).send('Installer not found');
  res.download(file, 'AgentInstaller.msi');
});

app.get('/installer/download/rpm', (req, res) => {
  const files = fs.readdirSync(INSTALLER_DIR).filter(f => f.endsWith('.rpm'));
  if (!files.length) return res.status(404).send('RPM installer not found');
  const file = path.join(INSTALLER_DIR, files[0]);
  res.download(file, files[0]);
});

app.get('/installer/download/deb', (req, res) => {
  const files = fs.readdirSync(INSTALLER_DIR).filter(f => f.endsWith('.deb'));
  if (!files.length) return res.status(404).send('DEB installer not found');
  const file = path.join(INSTALLER_DIR, files[0]);
  res.download(file, files[0]);
});

/* ================= LOGIN ================= */
app.get('/login', (req, res) => res.render('login', { error: null }));

app.post('/login', async (req, res) => {
  const { email, password } = req.body;
  const [[user]] = await db.query("SELECT * FROM users WHERE email = ?", [email]);
  if (!user || user.password !== password) {
    return res.render('login', { error: 'Invalid credentials' });
  }
  req.session.user = { id: user.id, name: user.name, email: user.email };
  res.redirect('/dashboard');
});

app.get('/logout', (req, res) => req.session.destroy(() => res.redirect('/login')));

/* ================= ROOT ================= */
app.get('/', (req, res) => {
  if (!req.session.user) return res.redirect('/login');
  res.redirect('/dashboard');
});

/* ================= DASHBOARD ================= */
app.get('/dashboard', isAuthenticated, async (req, res) => {
  const [[settings]] = await db.query("SELECT * FROM settings WHERE id = 1");

  const [newMachines] = await db.query(
    "SELECT * FROM machines WHERE is_new = 1 ORDER BY first_seen DESC"
  );

  const [machines] = await db.query(
    "SELECT * FROM machines WHERE is_new = 0 ORDER BY last_seen DESC"
  );

  res.render('machines', {
    machines,
    newMachines,
    currentVersion: settings.agent_version,
    currentInterval: settings.check_interval
  });
});

app.post('/machine/:id/dismiss-new', isAuthenticated, async (req, res) => {
  await db.query("UPDATE machines SET is_new = 0 WHERE id = ?", [req.params.id]);
  res.json({ ok: true });
});

/* ================= dashboard interactive view ================= */

// app.get('/dashboard/stats', isAuthenticated, async (req, res) => {
//   const [machines]            = await db.query("SELECT os, last_seen FROM machines");
//   const [topSoftware]         = await db.query(`
//     SELECT name, COUNT(DISTINCT machine_id) as count
//     FROM software GROUP BY name ORDER BY count DESC LIMIT 10
//   `);
//   const [[{ total }]]         = await db.query("SELECT COUNT(*) as total FROM machines");
//   const [[{ newCount }]]      = await db.query("SELECT COUNT(*) as newCount FROM machines WHERE is_new = 1");
//   const [[{ softwareTotal }]] = await db.query("SELECT COUNT(*) as softwareTotal FROM software");

//   const today        = new Date().toDateString();
//   const onlineCount  = machines.filter(m => m.last_seen && new Date(m.last_seen).toDateString() === today).length;
//   const offlineCount = machines.length - onlineCount;

//   res.render('stats', { machines, topSoftware, total, newCount, softwareTotal, onlineCount, offlineCount });
// });

app.get('/dashboard/stats', isAuthenticated, async (req, res) => {
  const [machines]            = await db.query("SELECT os, last_seen FROM machines");
  const [topSoftware]         = await db.query(`
    SELECT name, COUNT(DISTINCT machine_id) as count
    FROM software GROUP BY name ORDER BY count DESC LIMIT 10
  `);
  const [[{ total }]]         = await db.query("SELECT COUNT(*) as total FROM machines");
  const [[{ newCount }]]      = await db.query("SELECT COUNT(*) as newCount FROM machines WHERE is_new = 1");
  const [[{ softwareTotal }]] = await db.query("SELECT COUNT(*) as softwareTotal FROM software");
 
  const [nameRows] = await db.query("SELECT DISTINCT name FROM software ORDER BY name");
  const allSoftwareNames = nameRows.map(r => r.name);
 
  const [versionRows] = await db.query(`
    SELECT name, version, COUNT(DISTINCT machine_id) as count
    FROM software GROUP BY name, version ORDER BY name, count DESC
  `);
  const swVersionMap = {};
  versionRows.forEach(r => {
    if (!swVersionMap[r.name]) swVersionMap[r.name] = [];
    swVersionMap[r.name].push({ version: r.version, count: r.count });
  });
 
  const today       = new Date().toDateString();
  const onlineCount = machines.filter(m => m.last_seen && new Date(m.last_seen).toDateString() === today).length;
  const offlineCount = machines.length - onlineCount;
 
  const [machineRows] = await db.query(`
    SELECT s.name, m.hostname FROM software s
    JOIN machines m ON m.id = s.machine_id ORDER BY s.name, m.hostname
  `);
  const swMachineMap = {};
  machineRows.forEach(r => {
    if (!swMachineMap[r.name]) swMachineMap[r.name] = [];
    swMachineMap[r.name].push(r.hostname);
  });
 
  // ★ NEW: load all license entries and key by software_name
  const [licRows] = await db.query("SELECT * FROM software_licenses");
  const licenseMap = {};
  licRows.forEach(r => {
    licenseMap[r.software_name] = {
      id:              r.id,
      purchased_count: r.purchased_count,
      notes:           r.notes || ''
    };
  });
 
  res.render('stats', {
    machines, topSoftware, total, newCount, softwareTotal,
    onlineCount, offlineCount, allSoftwareNames, swVersionMap, swMachineMap,
    licenseMap   // ★ NEW
  });
});
 
/* ================= Delete Machine ================= */
app.delete('/machine/:id', isAuthenticated, async (req, res) => {
  // console.log('DELETE hit for machine id:', req.params.id);
  const conn = await db.getConnection();
  try {
    await conn.beginTransaction();
    await conn.query("DELETE FROM software WHERE machine_id = ?", [req.params.id]);
    await conn.query("DELETE FROM hardware_history WHERE machine_id = ?", [req.params.id]);
    await conn.query("DELETE FROM machines WHERE id = ?", [req.params.id]);
    await conn.commit();
    res.json({ ok: true });
  } catch (err) {
    await conn.rollback();
    res.status(500).json({ error: err.message });
  } finally {
    conn.release();
  }
});
/* ================= MACHINE SOFTWARE ================= */
app.get('/machine/:id', isAuthenticated, async (req, res) => {
  const machineId = req.params.id;
  const [[machine]] = await db.query("SELECT hostname FROM machines WHERE id = ?", [machineId]);

  const [software] = await db.query(
    "SELECT name, version, publisher, install_date FROM software WHERE machine_id=? ORDER BY name",
    [machineId]
  );

  // Load canonical mappings from DB
  const [mappings] = await db.query("SELECT canonical_name, member_name FROM software_groups");
  const canonicalMap = {};
  mappings.forEach(m => {
    canonicalMap[m.member_name.toLowerCase()] = m.canonical_name.toLowerCase();
  });
// const resolveKey = (name) => {
//   return canonicalMap[name.toLowerCase()] || name.toLowerCase();
// };
  // Resolve key: Level 1 = DB mapping, Level 2 = auto-normalize
  const resolveKey = (name) => {
    // Level 1: exact match from software_groups table
    if (canonicalMap[name.toLowerCase()]) {
      return canonicalMap[name.toLowerCase()];
    }

    // Level 2: auto-normalize fallback (strip version numbers, arch, edition suffixes)
    return name
      .toLowerCase()
      .replace(/\s+v?\d+[\d.]*(\s*\(.*?\))?/g, '')  // strip version numbers like "25.01 (x64)"
      .replace(/\s+\(.*?\)/g, '')                     // strip any remaining parentheticals
      .replace(/\s+(x64|x86|32-bit|64-bit|edition|version)\b/gi, '') // strip arch/edition words
      .trim();
  };

  // Build latest version map using canonical keys
  const [allSoftware] = await db.query("SELECT name, version FROM software");
  const latestMap = {};
  allSoftware.forEach(s => {
    const key = resolveKey(s.name);
    if (!latestMap[key] || compareVersions(s.version, latestMap[key]) > 0) {
      latestMap[key] = s.version;
    }
  });

  software.forEach(s => {
    s.canonicalKey = resolveKey(s.name);
    s.normalizedKey = s.canonicalKey;
    s.latest = latestMap[s.canonicalKey] || s.version;
    s.status = compareVersions(s.version, s.latest) >= 0 ? 'LATEST' : 'OUTDATED';
  });

  software.sort((a, b) => a.canonicalKey.localeCompare(b.canonicalKey) || a.name.localeCompare(b.name));

  res.render('software', { machine, software });
});
/* ================= SOFTWARE SEARCH ================= */
app.get('/search/software', isAuthenticated, async (req, res) => {
  const query = req.query.q || '';
  if (!query.trim()) return res.redirect('/dashboard');

  const [machines] = await db.query(`
    SELECT DISTINCT m.*, 
           GROUP_CONCAT(s.name ORDER BY s.name SEPARATOR ', ') as matched_software
    FROM machines m
    JOIN software s ON s.machine_id = m.id
    WHERE s.name LIKE ?
    GROUP BY m.id
    ORDER BY m.hostname
  `, [`%${query}%`]);

  res.render('machines', {
    machines,
    currentVersion: null,
    currentInterval: null,
    searchQuery: query,
    isSearchResult: true
  });
});
// /* ================= SOFTWARE REPORT ================= */
// app.get('/report/software', isAuthenticated, async (req, res) => {
//   const platform = req.query.platform || 'all';
//   const page = parseInt(req.query.page) || 1;
//   const limit = 100;
//   const offset = (page - 1) * limit;

//   let platformFilter = '';
//   let platformLabel = 'All Platforms';

//   if (platform === 'linux') {
//     platformFilter = "AND LOWER(m.os) LIKE '%linux%'";
//     platformLabel = 'Linux';
//   } else if (platform === 'windows') {
//     platformFilter = "AND LOWER(m.os) LIKE '%windows%'";
//     platformLabel = 'Microsoft Windows';
//   }

//   // ✅ Count UNIQUE grouped rows (not raw rows)
//   const [[{ total }]] = await db.query(`
//     SELECT COUNT(*) as total FROM (
//       SELECT s.name, s.version, s.install_date
//       FROM software s
//       JOIN machines m ON m.id = s.machine_id
//       WHERE 1=1 ${platformFilter}
//       GROUP BY s.name, s.version, s.install_date
//     ) AS grouped
//   `);

//   // ✅ Total unique software names
//   const [[{ uniqueTotal }]] = await db.query(`
//     SELECT COUNT(DISTINCT s.name) as uniqueTotal
//     FROM software s
//     JOIN machines m ON m.id = s.machine_id
//     WHERE 1=1 ${platformFilter}
//   `);

//   const [rows] = await db.query(`
//     SELECT s.name, s.version, s.install_date,
//            COUNT(DISTINCT s.machine_id) as machine_count,
//            GROUP_CONCAT(DISTINCT m.hostname ORDER BY m.hostname SEPARATOR ', ') as machines
//     FROM software s
//     JOIN machines m ON m.id = s.machine_id
//     WHERE 1=1 ${platformFilter}
//     GROUP BY s.name, s.version, s.install_date
//     ORDER BY s.name, s.version
//     LIMIT ? OFFSET ?
//   `, [limit, offset]);

//   res.render('report_software', {
//     report: rows,
//     total,        // total grouped entries (6551)
//     uniqueTotal,  // unique software names (5344)
//     page,
//     totalPages: Math.ceil(total / limit),
//     generatedAt: new Date().toLocaleString(),
//     platformLabel,
//     platform
//   });
// });

/* ── POST /licenses/create-json — insert new entry ── */
app.post('/licenses/create-json', isAuthenticated, async (req, res) => {
  const { softwareName, purchasedCount, notes } = req.body;
  if (!softwareName || purchasedCount === undefined) {
    return res.status(400).json({ error: 'softwareName and purchasedCount are required' });
  }
  try {
    const [result] = await db.query(
      'INSERT INTO software_licenses (software_name, version, purchased_count, notes) VALUES (?, ?, ?, ?)',
      [softwareName.trim(), '—', parseInt(purchasedCount, 10), notes?.trim() || null]
    );
    res.json({ ok: true, id: result.insertId });
  } catch (err) {
    console.error('License create-json error:', err);
    res.status(500).json({ error: err.message });
  }
});
 
/* ── POST /licenses/:id/update-json — update existing entry ── */
app.post('/licenses/:id/update-json', isAuthenticated, async (req, res) => {
  const { purchasedCount, notes } = req.body;
  try {
    await db.query(
      'UPDATE software_licenses SET purchased_count = ?, notes = ?, updated_at = NOW() WHERE id = ?',
      [parseInt(purchasedCount, 10), notes?.trim() || null, req.params.id]
    );
    res.json({ ok: true, id: parseInt(req.params.id) });
  } catch (err) {
    console.error('License update-json error:', err);
    res.status(500).json({ error: err.message });
  }
});
 
/* ================================================================
   SOFTWARE GROUPS (Canonical Names)
================================================================ */

app.get('/admin/software-groups', isAuthenticated, async (req, res) => {
  const [nameRows] = await db.query("SELECT DISTINCT name FROM software ORDER BY name");
  const allNames = nameRows.map(r => r.name);

  const [mappings] = await db.query(
    "SELECT canonical_name, member_name FROM software_groups ORDER BY canonical_name, member_name"
  );

  const groupMap = {};
  const mappedSet = new Set();
  mappings.forEach(m => {
    if (!groupMap[m.canonical_name]) groupMap[m.canonical_name] = [];
    groupMap[m.canonical_name].push(m.member_name);
    mappedSet.add(m.member_name);
  });

  const canonicalGroups = Object.entries(groupMap).map(([canonical_name, members]) => ({ canonical_name, members }));
  const unmappedNames = allNames.filter(n => !mappedSet.has(n));
  const mappedCount = mappedSet.size;

  res.render('software_groups', { allNames, canonicalGroups, unmappedNames, mappedCount });
});

app.post('/admin/software-groups/add', isAuthenticated, async (req, res) => {
  const { canonical_name, member_name } = req.body;
  if (!canonical_name || !member_name) return res.redirect('/admin/software-groups');
  await db.query(
    "INSERT IGNORE INTO software_groups (canonical_name, member_name) VALUES (?, ?)",
    [canonical_name.trim(), member_name.trim()]
  );
  res.redirect('/admin/software-groups');
});

app.post('/admin/software-groups/remove-member', isAuthenticated, async (req, res) => {
  const { member_name } = req.body;
  await db.query("DELETE FROM software_groups WHERE member_name = ?", [member_name]);
  res.redirect('/admin/software-groups');
});

app.post('/admin/software-groups/delete-canonical', isAuthenticated, async (req, res) => {
  const { canonical_name } = req.body;
  await db.query("DELETE FROM software_groups WHERE canonical_name = ?", [canonical_name]);
  res.redirect('/admin/software-groups');
});

/* ================= HARDWARE HISTORY ================= */
app.get('/machine/:id/history', isAuthenticated, async (req, res) => {
  const machineId = req.params.id;
  const [[machine]] = await db.query(
    `SELECT hostname, ip_address, os, ram, disk, last_seen,
            c_used_gb, c_total_gb, d_used_gb, d_total_gb,
            disk_serial, network_info, all_disks, cpu_info, gpu_info, bitlocker_info
     FROM machines WHERE id = ?`,
    [machineId]
  );
 
  // Safe JSON parse helper (arrays)
  const safeParseJSON = (val) => {
    if (!val) return [];
    if (typeof val === 'object') return val; // MySQL already parsed it
    try { return JSON.parse(val); }
    catch (e) { return []; }
  };
 
  // Safe JSON parse helper (objects, e.g. bitlocker_info: { "C:": "status", ... })
  const safeParseJSONObject = (val) => {
    if (!val) return {};
    if (typeof val === 'object') return val;
    try { return JSON.parse(val); }
    catch (e) { return {}; }
  };
 
  machine.network_info    = safeParseJSON(machine.network_info);
  machine.all_disks       = safeParseJSON(machine.all_disks);
  machine.cpu_info        = safeParseJSON(machine.cpu_info);
  machine.gpu_info        = safeParseJSON(machine.gpu_info);
  machine.bitlocker_info  = safeParseJSONObject(machine.bitlocker_info);
 
  const [history] = await db.query(
    "SELECT * FROM hardware_history WHERE machine_id=? ORDER BY change_date DESC",
    [machineId]
  );
 
  res.render('hw_history', { machine, history });
});
/* ================= HARDWARE LOGS ================= */
app.get('/hardware-logs', async (req, res) => {
  try {
    const [logs] = await db.query(`
      SELECT h.*, m.hostname, m.ip_address,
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

/* ================= ADMIN PAGE ================= */
app.get('/admin', isAuthenticated, async (req, res) => {
  const [[settings]] = await db.query(
    "SELECT agent_version, check_interval, linux_agent_version, linux_check_interval FROM settings WHERE id = 1"
  );
  res.render('admin', {
    currentVersion:       settings.agent_version,
    currentInterval:      settings.check_interval,
    currentLinuxVersion:  settings.linux_agent_version  || '1.0.0',
    currentLinuxInterval: settings.linux_check_interval || 60
  });
});

/* ================= WINDOWS: SET INTERVAL ================= */
app.post('/admin/set-interval', async (req, res) => {
  const { seconds } = req.body;
  await db.query("UPDATE settings SET check_interval = ? WHERE id = 1", [parseInt(seconds)]);
  res.redirect('/admin');
});

/* ================= WINDOWS: PUSH UPDATE ================= */
app.post('/admin/push-update', upload.single('agentFile'), async (req, res) => {
  if (!req.file) return res.status(400).send('No file uploaded.');
  const [[config]] = await db.query("SELECT agent_version FROM settings WHERE id = 1");
  let parts = config.agent_version.split('.').map(Number);
  parts[2] += 1;
  await db.query("UPDATE settings SET agent_version = ? WHERE id = 1", [parts.join('.')]);
  res.redirect('/admin');
});

/* ================= WINDOWS: VERSION ENDPOINT (PUBLIC) ================= */
app.get('/agent/version', async (req, res) => {
  const [[config]] = await db.query("SELECT * FROM settings WHERE id = 1");
  res.json({
    version: config.agent_version,
    url: `${req.protocol}://${req.get('host')}/agent/download`,
    check_interval: config.check_interval
  });
});

/* ================= WINDOWS: DOWNLOAD (PUBLIC) ================= */
app.get('/agent/download', (req, res) => {
  res.download('./agent/agent.exe', 'agent.exe');
});

/* ================= WINDOWS: INSTALLER FILES (PUBLIC) ================= */
const AGENT_DIR = path.join(__dirname, 'do_not_touch_system');
const INSTALLER_FILES = ['agent.exe', 'agent_updater.exe', 'agent_updater.xml'];

app.get('/agent/installer/:filename', (req, res) => {
  const { filename } = req.params;
  if (!INSTALLER_FILES.includes(filename)) return res.status(403).json({ error: 'File not allowed' });
  const filePath = path.join(AGENT_DIR, filename);
  if (!fs.existsSync(filePath)) return res.status(404).json({ error: 'File not found' });
  res.download(filePath);
});

/* ================================================================
   LINUX ROUTES
================================================================ */

/* ── Linux: version endpoint (called by agent_updater.py) ── */
app.get('/agent_linux/version', async (req, res) => {
  const [[config]] = await db.query("SELECT * FROM settings WHERE id = 1");
  res.json({
    version:        config.linux_agent_version  || '1.0.0',
    url:            `${req.protocol}://${req.get('host')}/agent_linux/download/agent.py`,
    check_interval: config.linux_check_interval || 60
  });
});

/* ── Linux: set interval ── */
app.post('/admin/set-interval-linux', isAuthenticated, async (req, res) => {
  const { seconds } = req.body;
  await db.query("UPDATE settings SET linux_check_interval = ? WHERE id = 1", [parseInt(seconds)]);
  res.redirect('/admin');
});

/* ── Linux: push update (upload new agent.py) ── */
app.post('/admin/push-update-linux', isAuthenticated, uploadLinux.single('agentFile'), async (req, res) => {
  if (!req.file) return res.status(400).send('No file uploaded.');

  const [[config]] = await db.query("SELECT linux_agent_version FROM settings WHERE id = 1");
  let parts = (config.linux_agent_version || '1.0.0').split('.').map(Number);
  parts[2] += 1;
  const newVersion = parts.join('.');

  await db.query("UPDATE settings SET linux_agent_version = ? WHERE id = 1", [newVersion]);
  console.log(`[Linux] Agent updated to v${newVersion}`);
  res.redirect('/admin');
});

/* ── Linux: download agent files (PUBLIC — called by updater) ── */
const LINUX_AGENT_DIR = path.join(__dirname, 'agent_linux');
const LINUX_ALLOWED_FILES = ['agent.py', 'agent_updater.py'];

app.get('/agent_linux/download/:filename', (req, res) => {
  const { filename } = req.params;
  if (!LINUX_ALLOWED_FILES.includes(filename)) {
    return res.status(403).json({ error: 'File not allowed' });
  }
  const filePath = path.join(LINUX_AGENT_DIR, filename);
  if (!fs.existsSync(filePath)) {
    return res.status(404).json({ error: 'File not found' });
  }
  res.download(filePath, filename);
});

/* ================================================================
   AGENT REPORT — handles both Windows and Linux (same endpoint)
================================================================ */

// app.post('/agent/report', async (req, res) => {
//   const {
//     machine_uuid,
//     hostname,
//     ip,
//     os,
//     ram,
//     disk,
//     c_used_gb,
//     c_total_gb,
//     d_used_gb,
//     d_total_gb,
//     disk_serial,
//     software,
//     logged_in_users,
//     network_info,    // ← new
//     all_disks,       // ← new
//     cpu_info,         // ← new
//     gpu_info,        // ← new
//     bitlocker_info   // ← new
//   } = req.body;

//   if (!hostname || !Array.isArray(software)) {
//     return res.status(400).json({ error: 'Invalid payload' });
//   }

//   const conn = await db.getConnection();

//   try {
//     await conn.beginTransaction();

//     await conn.query(
//   `INSERT INTO machines (
//     machine_uuid, hostname, ip_address, os, ram, disk, last_seen,
//     c_used_gb, c_total_gb, d_used_gb, d_total_gb, disk_serial,
//     logged_in_users, network_info, all_disks, cpu_info, gpu_info,bitlocker_info,
//     first_seen, is_new
//   )
//   VALUES (?, ?, ?, ?, ?, ?, NOW(), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NOW(), 1)
//   ON DUPLICATE KEY UPDATE
//     hostname        = VALUES(hostname),
//     ip_address      = VALUES(ip_address),
//     os              = VALUES(os),
//     ram             = VALUES(ram),
//     disk            = VALUES(disk),
//     last_seen       = NOW(),
//     c_used_gb       = VALUES(c_used_gb),
//     c_total_gb      = VALUES(c_total_gb),
//     d_used_gb       = VALUES(d_used_gb),
//     d_total_gb      = VALUES(d_total_gb),
//     disk_serial     = VALUES(disk_serial),
//     logged_in_users = VALUES(logged_in_users),
//     network_info    = VALUES(network_info),
//     all_disks       = VALUES(all_disks),
//     cpu_info        = VALUES(cpu_info),
//     gpu_info        = VALUES(gpu_info),
//     bitlocker_info  = VALUES(bitlocker_info),
//     hw_changed = IF(
//       VALUES(ram) != ram OR VALUES(disk) != disk OR VALUES(disk_serial) != disk_serial,
//       1, 0
//     )
//     -- is_new and first_seen are intentionally NOT here,

//     -- first_seen intentionally NOT updated`,
//       [
//         machine_uuid,   // ← missing tha
//         hostname,
//         ip,
//         os,
//         ram,
//         disk,
//         c_used_gb,
//         c_total_gb,
//         d_used_gb,
//         d_total_gb,
//         disk_serial,
//         logged_in_users ? JSON.stringify(logged_in_users) : null,
//         network_info    ? JSON.stringify(network_info)    : null,
//         all_disks       ? JSON.stringify(all_disks)       : null,
//         cpu_info        ? JSON.stringify(cpu_info)        : null,
//         gpu_info        ? JSON.stringify(gpu_info)        : null,
//         bitlocker_info  ? JSON.stringify(bitlocker_info)  : null
//       ]
//     );

//     const [[machine]] = await conn.query(
//       "SELECT id FROM machines WHERE hostname = ?",
//       [hostname]
//     );

//     if (!machine) {
//       throw new Error("Machine insert/update failed");
//     }

//     const machineId = machine.id;

//     await conn.query(
//       "DELETE FROM software WHERE machine_id = ?",
//       [machineId]
//     );

//     if (software.length) {
//       const values = software.map(s => [
//         machineId,
//         s.name,
//         s.version,
//         s.publisher,
//         s.hash,
//         s.install_date ? s.install_date.replace(/\r\n|\r|\n/g, '|').split('|')[0].trim().substring(0, 50) : null
//       ]);

//       await conn.query(
//         "INSERT INTO software (machine_id, name, version, publisher, hash, install_date) VALUES ?",
//         [values]
//       );
//     }

//     await conn.commit();
//     res.json({ status: 'ok' });

//   } catch (err) {
//     await conn.rollback();
//     console.error(err);
//     res.status(500).json({ error: err.message });
//   } finally {
//     conn.release();
//   }

// });

app.post('/agent/report', async (req, res) => {
  const {
    machine_uuid,
    hostname,
    ip,
    os,
    ram,
    disk,
    c_used_gb,
    c_total_gb,
    d_used_gb,
    d_total_gb,
    disk_serial,
    software,
    logged_in_users,
    network_info,
    all_disks,
    cpu_info,
    gpu_info,
    bitlocker_info
  } = req.body;

  if (!hostname || !Array.isArray(software)) {
    return res.status(400).json({ error: 'Invalid payload' });
  }

  const conn = await db.getConnection();

  try {
    await conn.beginTransaction();

    // ── STEP 1: Fetch existing row BEFORE overwriting it ──
    const [[existing]] = await conn.query(
      "SELECT * FROM machines WHERE hostname = ?",
      [hostname]
    );

    // ── STEP 2: Detect hardware changes ──
    const isJsonEqual = (a, b) => {
      const normalize = v => (v ? JSON.stringify(v) : null);
      const parseIfString = v => {
        if (typeof v === 'string') { try { return JSON.parse(v); } catch { return v; } }
        return v;
      };
      return normalize(parseIfString(a)) === normalize(parseIfString(b));
    };

    let hwChanged = false;

    if (existing) {
      const fieldsToWatch = {
        ram: [existing.ram, ram],
        disk: [existing.disk, disk],
        disk_serial: [existing.disk_serial, disk_serial],
        cpu_info: [existing.cpu_info, cpu_info],
        gpu_info: [existing.gpu_info, gpu_info],
        network_info: [existing.network_info, network_info],
        all_disks: [existing.all_disks, all_disks],
        bitlocker_info: [existing.bitlocker_info, bitlocker_info],
      };

      const changedFields = Object.entries(fieldsToWatch)
        .filter(([_, [oldVal, newVal]]) => !isJsonEqual(oldVal, newVal))
        .map(([key]) => key);

      hwChanged = changedFields.length > 0;
    }

    // ── STEP 3: Upsert the machine row ──
    await conn.query(
      `INSERT INTO machines (
        machine_uuid, hostname, ip_address, os, ram, disk, last_seen,
        c_used_gb, c_total_gb, d_used_gb, d_total_gb, disk_serial,
        logged_in_users, network_info, all_disks, cpu_info, gpu_info, bitlocker_info,
        first_seen, is_new, hw_changed
      )
      VALUES (?, ?, ?, ?, ?, ?, NOW(), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NOW(), 1, ?)
      ON DUPLICATE KEY UPDATE
        hostname        = VALUES(hostname),
        ip_address      = VALUES(ip_address),
        os              = VALUES(os),
        ram             = VALUES(ram),
        disk            = VALUES(disk),
        last_seen       = NOW(),
        c_used_gb       = VALUES(c_used_gb),
        c_total_gb      = VALUES(c_total_gb),
        d_used_gb       = VALUES(d_used_gb),
        d_total_gb      = VALUES(d_total_gb),
        disk_serial     = VALUES(disk_serial),
        logged_in_users = VALUES(logged_in_users),
        network_info    = VALUES(network_info),
        all_disks       = VALUES(all_disks),
        cpu_info        = VALUES(cpu_info),
        gpu_info        = VALUES(gpu_info),
        bitlocker_info  = VALUES(bitlocker_info),
        hw_changed      = VALUES(hw_changed)
        -- is_new and first_seen intentionally NOT updated here`,
      [
        machine_uuid,
        hostname,
        ip,
        os,
        ram,
        disk,
        c_used_gb,
        c_total_gb,
        d_used_gb,
        d_total_gb,
        disk_serial,
        logged_in_users ? JSON.stringify(logged_in_users) : null,
        network_info    ? JSON.stringify(network_info)    : null,
        all_disks       ? JSON.stringify(all_disks)       : null,
        cpu_info        ? JSON.stringify(cpu_info)        : null,
        gpu_info        ? JSON.stringify(gpu_info)        : null,
        bitlocker_info  ? JSON.stringify(bitlocker_info)  : null,
        hwChanged ? 1 : 0
      ]
    );

    const [[machine]] = await conn.query(
      "SELECT id FROM machines WHERE hostname = ?",
      [hostname]
    );

    if (!machine) {
      throw new Error("Machine insert/update failed");
    }

    const machineId = machine.id;

    // ── STEP 4: Write a history snapshot only if something changed ──
    if (hwChanged) {
      await conn.query(
        `INSERT INTO hardware_history
          (machine_id, ram, disk, disk_serial, cpu_info, gpu_info, network_info, all_disks, bitlocker_info)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        [
          machineId,
          ram, disk, disk_serial,
          cpu_info       ? JSON.stringify(cpu_info)       : null,
          gpu_info       ? JSON.stringify(gpu_info)       : null,
          network_info   ? JSON.stringify(network_info)   : null,
          all_disks      ? JSON.stringify(all_disks)      : null,
          bitlocker_info ? JSON.stringify(bitlocker_info) : null,
        ]
      );
    }

    // ── Software sync (unchanged) ──
    await conn.query(
      "DELETE FROM software WHERE machine_id = ?",
      [machineId]
    );

    if (software.length) {
      const values = software.map(s => [
        machineId,
        s.name,
        s.version,
        s.publisher,
        s.hash,
        s.install_date ? s.install_date.replace(/\r\n|\r|\n/g, '|').split('|')[0].trim().substring(0, 50) : null
      ]);

      await conn.query(
        "INSERT INTO software (machine_id, name, version, publisher, hash, install_date) VALUES ?",
        [values]
      );
    }

    await conn.commit();
    res.json({ status: 'ok' });

  } catch (err) {
    await conn.rollback();
    console.error(err);
    res.status(500).json({ error: err.message });
  } finally {
    conn.release();
  }
});
/* ================================================================
   FAVOURITE LISTS
================================================================ */

// GET all lists + their members for the logged-in user
app.get('/fav-lists', isAuthenticated, async (req, res) => {
  const userId = req.session.user.id;
  const [lists] = await db.query(
    'SELECT * FROM fav_lists WHERE user_id = ? ORDER BY created_at ASC',
    [userId]
  );
  const [members] = await db.query(
    `SELECT m.fav_list_id, m.software_name
     FROM fav_list_members m
     JOIN fav_lists l ON l.id = m.fav_list_id
     WHERE l.user_id = ?`,
    [userId]
  );
  // attach members array to each list
  lists.forEach(l => {
    l.members = members.filter(m => m.fav_list_id === l.id).map(m => m.software_name);
  });
  res.json(lists);
});

// POST create a new list
app.post('/fav-lists/create', isAuthenticated, async (req, res) => {
  const { name } = req.body;
  if (!name || !name.trim()) return res.status(400).json({ error: 'Name is required' });
  const userId = req.session.user.id;
  const [result] = await db.query(
    'INSERT INTO fav_lists (user_id, name) VALUES (?, ?)',
    [userId, name.trim()]
  );
  res.json({ ok: true, id: result.insertId, name: name.trim(), members: [] });
});

// POST add a software to a list
app.post('/fav-lists/:id/add', isAuthenticated, async (req, res) => {
  const { software_name } = req.body;
  if (!software_name) return res.status(400).json({ error: 'software_name is required' });
  // verify list belongs to this user
  const [[list]] = await db.query(
    'SELECT id FROM fav_lists WHERE id = ? AND user_id = ?',
    [req.params.id, req.session.user.id]
  );
  if (!list) return res.status(403).json({ error: 'Not found' });
  await db.query(
    'INSERT IGNORE INTO fav_list_members (fav_list_id, software_name) VALUES (?, ?)',
    [req.params.id, software_name]
  );
  res.json({ ok: true });
});

// POST remove a software from a list
app.post('/fav-lists/:id/remove', isAuthenticated, async (req, res) => {
  const { software_name } = req.body;
  const [[list]] = await db.query(
    'SELECT id FROM fav_lists WHERE id = ? AND user_id = ?',
    [req.params.id, req.session.user.id]
  );
  if (!list) return res.status(403).json({ error: 'Not found' });
  await db.query(
    'DELETE FROM fav_list_members WHERE fav_list_id = ? AND software_name = ?',
    [req.params.id, software_name]
  );
  res.json({ ok: true });
});

// POST rename a list
app.post('/fav-lists/:id/rename', isAuthenticated, async (req, res) => {
  const { name } = req.body;
  if (!name || !name.trim()) return res.status(400).json({ error: 'Name is required' });
  const [[list]] = await db.query(
    'SELECT id FROM fav_lists WHERE id = ? AND user_id = ?',
    [req.params.id, req.session.user.id]
  );
  if (!list) return res.status(403).json({ error: 'Not found' });
  await db.query('UPDATE fav_lists SET name = ? WHERE id = ?', [name.trim(), req.params.id]);
  res.json({ ok: true });
});

// DELETE a list (cascades to members)
app.delete('/fav-lists/:id', isAuthenticated, async (req, res) => {
  const [[list]] = await db.query(
    'SELECT id FROM fav_lists WHERE id = ? AND user_id = ?',
    [req.params.id, req.session.user.id]
  );
  if (!list) return res.status(403).json({ error: 'Not found' });
  await db.query('DELETE FROM fav_lists WHERE id = ?', [req.params.id]);
  res.json({ ok: true });
});
/* ================= START ================= */
app.listen(3000, '0.0.0.0', () => {
  console.log('✅ Inventory server running on port 3000');
});