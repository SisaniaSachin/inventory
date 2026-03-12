// Node 18+ has fetch built-in

async function fetchJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Failed: ${url}`);
  return res.json();
}

async function fetchText(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Failed: ${url}`);
  return res.text();
}

/* ---------- Vendor-specific fetchers ---------- */

async function chromeLatest() {
  const data = await fetchJSON(
    "https://versionhistory.googleapis.com/v1/chrome/platforms/win/channels/stable/versions"
  );
  return data.versions[0].version;
}

async function firefoxLatest() {
  const data = await fetchJSON(
    "https://product-details.mozilla.org/1.0/firefox_versions.json"
  );
  return data.LATEST_FIREFOX_VERSION;
}

async function edgeLatest() {
  const data = await fetchJSON(
    "https://edgeupdates.microsoft.com/api/products"
  );
  const stable = data.find(p => p.Product === "Stable");
  return stable.Releases[0].ProductVersion;
}

async function openOfficeLatest() {
  const data = await fetchJSON(
    "https://sourceforge.net/projects/openofficeorg.mirror/best_release.json"
  );
  const filename = data.platform_releases.windows.filename;
  return filename.split("/")[1];
}

/* ---------- Chocolatey fallback (Windows) ---------- */

async function chocoLatest(pkg) {
  const xml = await fetchText(
    `https://community.chocolatey.org/api/v2/Packages()?$filter=Id eq '${pkg}'`
  );
  const match = xml.match(/<d:Version>([^<]+)<\/d:Version>/);
  return match ? match[1] : null;
}

/* ---------- Repology fallback (Linux / cross-platform) ---------- */

async function repologyLatest(pkg) {
  try {
    const cleanPkg = pkg.toLowerCase().replace(/\s+/g, "");
    const data = await fetchJSON(`https://repology.org/api/v1/project/${cleanPkg}`);

    if (!Array.isArray(data) || data.length === 0) return null;

    const versions = data
      .map(d => d.version)
      .filter(v => v)
      .sort((a, b) => {
        const pa = a.split(".").map(Number);
        const pb = b.split(".").map(Number);
        for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
          const x = pa[i] || 0;
          const y = pb[i] || 0;
          if (x !== y) return y - x; // descending
        }
        return 0;
      });

    return versions[0] || null;
  } catch (err) {
    return null;
  }
}

/* ---------- Software maps ---------- */

const softwareMap = {
  "google chrome": chromeLatest,
  "chrome": chromeLatest,
  "Mozilla Firefox (x64 en-US)": firefoxLatest,
  "microsoft edge": edgeLatest,
  "edge": edgeLatest,
  "openoffice": openOfficeLatest,
  "apache openoffice": openOfficeLatest
};

const chocoNameMap = {
 "microsoft visual c++ 2015-2022 redistributable": "vcredist140",
  "7 zip": "7zip",
  "notepad++": "notepadplusplus",
  "git": "git",
  "teamviewer": "teamviewer",
  "teracopy": "teracopy",
  "winscp": "winscp",
  "vlc": "vlc"
};

/* ---------- Main function ---------- */

async function getLatestVersion(softwareName) {
  const key = softwareName.toLowerCase();

  if (softwareMap[key]) return await softwareMap[key]();

  const chocoPkg = chocoNameMap[key] || key.replace(/\s+/g, "");
  let version = await chocoLatest(chocoPkg);
  if (version) return version;

  version = await repologyLatest(key);
  if (version) return version;

  return null;
}
module.exports = { getLatestVersion };