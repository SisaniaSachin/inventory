// reports.js
// Builds a multi-sheet Excel workbook covering the 6 director-level report topics.
// Requires: npm install exceljs

const ExcelJS = require('exceljs');

/* ================= SHARED STYLING HELPERS ================= */
const HEADER_FILL = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FF1F2937' } };
const HEADER_FONT = { bold: true, color: { argb: 'FFFFFFFF' } };
const FLAG_FILL_BAD  = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFFCA5A5' } }; // red
const FLAG_FILL_WARN = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFFDE68A' } }; // amber
const FLAG_FILL_GOOD = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFBBF7D0' } }; // green

function styleHeaderRow(row) {
  row.eachCell(cell => {
    cell.fill = HEADER_FILL;
    cell.font = HEADER_FONT;
    cell.alignment = { vertical: 'middle', horizontal: 'left' };
  });
  row.height = 20;
}

function autoWidth(sheet) {
  sheet.columns.forEach(col => {
    let max = 10;
    col.eachCell({ includeEmpty: true }, cell => {
      const len = cell.value ? String(cell.value).length : 0;
      if (len > max) max = len;
    });
    col.width = Math.min(max + 3, 50);
  });
}

function addSheet(workbook, name, columns) {
  const sheet = workbook.addWorksheet(name, {
    views: [{ state: 'frozen', ySplit: 1 }]
  });
  sheet.columns = columns;
  styleHeaderRow(sheet.getRow(1));
  return sheet;
}

/* ================================================================
   1. FLEET HEALTH SUMMARY
================================================================ */
async function buildFleetHealth(db, workbook) {
  const [machines] = await db.query("SELECT os, last_seen, c_used_gb, c_total_gb, d_used_gb, d_total_gb FROM machines");
  const [[{ total }]] = await db.query("SELECT COUNT(*) as total FROM machines");
  const [[{ newCount }]] = await db.query("SELECT COUNT(*) as newCount FROM machines WHERE is_new = 1");
  const [[{ softwareTotal }]] = await db.query("SELECT COUNT(*) as softwareTotal FROM software");

  const today = new Date().toDateString();
  const onlineCount = machines.filter(m => m.last_seen && new Date(m.last_seen).toDateString() === today).length;
  const offlineCount = total - onlineCount;

  const osCounts = {};
  machines.forEach(m => {
    const key = (m.os || 'Unknown').trim();
    osCounts[key] = (osCounts[key] || 0) + 1;
  });

  const lowDiskMachines = machines.filter(m => {
    const cPct = m.c_total_gb ? (m.c_used_gb / m.c_total_gb) * 100 : 0;
    const dPct = m.d_total_gb ? (m.d_used_gb / m.d_total_gb) * 100 : 0;
    return cPct >= 85 || dPct >= 85;
  }).length;

  const sheet = addSheet(workbook, '1. Fleet Health', [
    { header: 'Metric', key: 'metric', width: 35 },
    { header: 'Value', key: 'value', width: 20 }
  ]);

  sheet.addRows([
    { metric: 'Total Machines', value: total },
    { metric: 'Online Today', value: onlineCount },
    { metric: 'Offline / Not Checked In Today', value: offlineCount },
    { metric: 'New Machines (Unreviewed)', value: newCount },
    { metric: 'Total Software Installs (all machines)', value: softwareTotal },
    { metric: 'Machines Over 85% Disk Usage', value: lowDiskMachines },
    {},
    { metric: 'OS Breakdown', value: '' },
    ...Object.entries(osCounts).map(([os, count]) => ({ metric: `  ${os}`, value: count }))
  ]);

  autoWidth(sheet);
  return { total, onlineCount, offlineCount, newCount, softwareTotal, lowDiskMachines };
}

/* ================================================================
   2. SOFTWARE LICENSE COMPLIANCE
================================================================ */
async function buildLicenseCompliance(db, workbook) {
  const [licenses] = await db.query("SELECT * FROM software_licenses");
  const [installCounts] = await db.query(`
    SELECT name, COUNT(DISTINCT machine_id) as installed_count
    FROM software GROUP BY name
  `);
  const installMap = {};
  installCounts.forEach(r => { installMap[r.name.toLowerCase()] = r.installed_count; });

  const sheet = addSheet(workbook, '2. License Compliance', [
    { header: 'Software Name', key: 'name', width: 30 },
    { header: 'Purchased Licenses', key: 'purchased', width: 18 },
    { header: 'Installed Count', key: 'installed', width: 16 },
    { header: 'Status', key: 'status', width: 16 },
    { header: 'Notes', key: 'notes', width: 30 }
  ]);

  let overCount = 0, underused = 0;
  licenses.forEach(lic => {
    const installed = installMap[lic.software_name.toLowerCase()] || 0;
    let status = 'Compliant';
    let fill = FLAG_FILL_GOOD;
    if (installed > lic.purchased_count) { status = 'OVER — Non-compliant'; fill = FLAG_FILL_BAD; overCount++; }
    else if (lic.purchased_count > 0 && installed < lic.purchased_count * 0.5) { status = 'Underused'; fill = FLAG_FILL_WARN; underused++; }

    const row = sheet.addRow({
      name: lic.software_name,
      purchased: lic.purchased_count,
      installed,
      status,
      notes: lic.notes || ''
    });
    row.getCell('status').fill = fill;
  });

  autoWidth(sheet);
  return { totalTitles: licenses.length, overCount, underused };
}

/* ================================================================
   3. SECURITY & PATCH POSTURE
================================================================ */
async function buildSecurityPosture(db, workbook) {
  // Outdated software instances (compare version per canonical-ish name; simple exact-name latest-version comparison)
  const [allSoftware] = await db.query(`
    SELECT s.name, s.version, m.hostname
    FROM software s JOIN machines m ON m.id = s.machine_id
  `);
  const compareVersions = (v1, v2) => {
    const a = (v1 || '').split('.').map(n => parseInt(n) || 0);
    const b = (v2 || '').split('.').map(n => parseInt(n) || 0);
    for (let i = 0; i < Math.max(a.length, b.length); i++) {
      if ((a[i] || 0) > (b[i] || 0)) return 1;
      if ((a[i] || 0) < (b[i] || 0)) return -1;
    }
    return 0;
  };
  const latestMap = {};
  allSoftware.forEach(s => {
    const key = s.name.toLowerCase();
    if (!latestMap[key] || compareVersions(s.version, latestMap[key]) > 0) latestMap[key] = s.version;
  });
  const outdated = allSoftware.filter(s => compareVersions(s.version, latestMap[s.name.toLowerCase()]) < 0);

  // Unencrypted machines (any drive not "Encrypted" or "On")
  const [machines] = await db.query("SELECT hostname, ip_address, bitlocker_info, last_seen FROM machines");
  const unencrypted = machines.filter(m => {
    if (!m.bitlocker_info) return true;
    let info = m.bitlocker_info;
    if (typeof info === 'string') { try { info = JSON.parse(info); } catch { return true; } }
    const values = Object.values(info || {});
    if (!values.length) return true;
    return values.some(v => !/on|encrypted/i.test(String(v)));
  });

  // Stale machines (no check-in in 14+ days)
  const staleCutoff = new Date(Date.now() - 14 * 24 * 60 * 60 * 1000);
  const stale = machines.filter(m => !m.last_seen || new Date(m.last_seen) < staleCutoff);

  const sheet = addSheet(workbook, '3. Security Posture', [
    { header: 'Category', key: 'category', width: 22 },
    { header: 'Machine / Software', key: 'item', width: 30 },
    { header: 'Detail', key: 'detail', width: 30 }
  ]);

  outdated.slice(0, 500).forEach(s => {
    sheet.addRow({ category: 'Outdated Software', item: `${s.hostname} — ${s.name}`, detail: `Installed ${s.version}, latest seen ${latestMap[s.name.toLowerCase()]}` })
      .getCell('category').fill = FLAG_FILL_WARN;
  });
  unencrypted.forEach(m => {
    sheet.addRow({ category: 'Unencrypted Drive', item: m.hostname, detail: m.ip_address || '' })
      .getCell('category').fill = FLAG_FILL_BAD;
  });
  stale.forEach(m => {
    sheet.addRow({ category: 'Stale Check-in (14+ days)', item: m.hostname, detail: m.last_seen ? new Date(m.last_seen).toLocaleString() : 'Never reported' })
      .getCell('category').fill = FLAG_FILL_WARN;
  });

  autoWidth(sheet);
  return { outdatedCount: outdated.length, unencryptedCount: unencrypted.length, staleCount: stale.length };
}

/* ================================================================
   4. HARDWARE LIFECYCLE & CHANGE TRACKING
================================================================ */
async function buildHardwareLifecycle(db, workbook) {
  const [history] = await db.query(`
    SELECT h.*, m.hostname
    FROM hardware_history h JOIN machines m ON m.id = h.machine_id
    ORDER BY h.change_date DESC
    LIMIT 1000
  `);

  const sheet = addSheet(workbook, '4. Hardware Changes', [
    { header: 'Hostname', key: 'hostname', width: 22 },
    { header: 'Change Date', key: 'date', width: 20 },
    { header: 'RAM', key: 'ram', width: 12 },
    { header: 'Disk', key: 'disk', width: 12 },
    { header: 'Disk Serial', key: 'serial', width: 20 },
    { header: 'CPU', key: 'cpu', width: 30 },
    { header: 'GPU', key: 'gpu', width: 30 }
  ]);

  history.forEach(h => {
    const safe = v => {
      if (!v) return '';
      if (typeof v === 'object') return JSON.stringify(v);
      try { return JSON.stringify(JSON.parse(v)); } catch { return String(v); }
    };
    sheet.addRow({
      hostname: h.hostname,
      date: h.change_date ? new Date(h.change_date).toLocaleString() : '',
      ram: h.ram,
      disk: h.disk,
      serial: h.disk_serial,
      cpu: safe(h.cpu_info),
      gpu: safe(h.gpu_info)
    });
  });

  autoWidth(sheet);
  return { changeCount: history.length };
}

/* ================================================================
   5. NEW / UNMANAGED ASSET DISCOVERY
================================================================ */
async function buildNewAssets(db, workbook) {
  const [newMachines] = await db.query(
    "SELECT hostname, ip_address, os, first_seen FROM machines WHERE is_new = 1 ORDER BY first_seen DESC"
  );

  const sheet = addSheet(workbook, '5. New Assets', [
    { header: 'Hostname', key: 'hostname', width: 25 },
    { header: 'IP Address', key: 'ip', width: 18 },
    { header: 'OS', key: 'os', width: 25 },
    { header: 'First Seen', key: 'first_seen', width: 20 }
  ]);

  newMachines.forEach(m => {
    sheet.addRow({
      hostname: m.hostname,
      ip: m.ip_address,
      os: m.os,
      first_seen: m.first_seen ? new Date(m.first_seen).toLocaleString() : ''
    });
  });

  autoWidth(sheet);
  return { newAssetCount: newMachines.length };
}

/* ================================================================
   6. SOFTWARE RATIONALIZATION
================================================================ */
async function buildRationalization(db, workbook) {
  const [rows] = await db.query(`
    SELECT name, COUNT(DISTINCT machine_id) as machine_count
    FROM software GROUP BY name ORDER BY machine_count ASC
  `);
  const lowUse = rows.filter(r => r.machine_count <= 2);

  const sheet = addSheet(workbook, '6. Rationalization', [
    { header: 'Software Name', key: 'name', width: 35 },
    { header: 'Machines Installed On', key: 'count', width: 20 },
    { header: 'Flag', key: 'flag', width: 25 }
  ]);

  lowUse.forEach(r => {
    sheet.addRow({ name: r.name, count: r.machine_count, flag: 'Low usage — review for consolidation' })
      .getCell('flag').fill = FLAG_FILL_WARN;
  });

  autoWidth(sheet);
  return { lowUseCount: lowUse.length, totalTitles: rows.length };
}

/* ================================================================
   OVERALL SUMMARY SHEET (built last, inserted first)
================================================================ */
function buildSummarySheet(sheet, results, selectedTopics) {
  sheet.views = [{ state: 'frozen', ySplit: 2 }];
  sheet.getColumn(1).width = 40;
  sheet.getColumn(2).width = 20;
  sheet.getColumn(3).width = 45;

  sheet.mergeCells('A1:C1');
  const title = sheet.getCell('A1');
  title.value = `Inventory Report — Generated ${new Date().toLocaleString()}`;
  title.font = { bold: true, size: 14 };

  const headerRow = sheet.getRow(2);
  headerRow.values = ['Topic', 'Key Metric', 'Notes'];
  styleHeaderRow(headerRow);

  const lines = [];

  if (results.fleet) {
    lines.push(['Fleet Health', `${results.fleet.total} machines`, `${results.fleet.onlineCount} online today, ${results.fleet.newCount} unreviewed new machines, ${results.fleet.lowDiskMachines} low on disk`]);
  }
  if (results.license) {
    lines.push(['License Compliance', `${results.license.overCount} over-licensed`, `${results.license.totalTitles} titles tracked, ${results.license.underused} underused (potential savings)`]);
  }
  if (results.security) {
    lines.push(['Security Posture', `${results.security.outdatedCount} outdated installs`, `${results.security.unencryptedCount} unencrypted machines, ${results.security.staleCount} stale (14+ days no check-in)`]);
  }
  if (results.hardware) {
    lines.push(['Hardware Changes', `${results.hardware.changeCount} changes logged`, 'See "4. Hardware Changes" tab for full history']);
  }
  if (results.newAssets) {
    lines.push(['New Assets', `${results.newAssets.newAssetCount} unreviewed`, 'Machines discovered but not yet acknowledged']);
  }
  if (results.rationalization) {
    lines.push(['Software Rationalization', `${results.rationalization.lowUseCount} low-use titles`, `Out of ${results.rationalization.totalTitles} total software titles — candidates for consolidation`]);
  }

  lines.forEach((l, i) => {
    const row = sheet.addRow(l);
    if (i % 2 === 1) {
      row.eachCell(cell => { cell.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFF3F4F6' } }; });
    }
  });
}

/* ================================================================
   MAIN ENTRYPOINT
================================================================ */
const TOPIC_BUILDERS = {
  fleet: { key: 'fleet', fn: buildFleetHealth },
  license: { key: 'license', fn: buildLicenseCompliance },
  security: { key: 'security', fn: buildSecurityPosture },
  hardware: { key: 'hardware', fn: buildHardwareLifecycle },
  newAssets: { key: 'newAssets', fn: buildNewAssets },
  rationalization: { key: 'rationalization', fn: buildRationalization }
};

async function buildReportWorkbook(topics, db) {
  const workbook = new ExcelJS.Workbook();
  workbook.creator = 'Inventory System';
  workbook.created = new Date();

  // Create the Summary sheet FIRST (empty) so it lands as the first tab —
  // exceljs orders sheets by worksheet-creation order, not by when rows are added.
  const summarySheet = workbook.addWorksheet('Summary');

  const results = {};

  // Build each selected topic sheet, collecting summary stats
  for (const topic of topics) {
    const builder = TOPIC_BUILDERS[topic];
    if (!builder) continue;
    results[builder.key] = await builder.fn(db, workbook);
  }

  // Now populate the (already-first) summary sheet with the collected stats
  buildSummarySheet(summarySheet, results, topics);

  return workbook;
}

module.exports = { buildReportWorkbook, TOPIC_BUILDERS };