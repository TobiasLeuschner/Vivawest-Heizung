// Prüft einen Pull Request auf riskante Änderungen und fasst den Status der
// Checks in einem Kommentar zusammen. Läuft mit actions/github-script.
//
// Sicherheit: Der Code aus dem PR wird nie ausgecheckt oder ausgeführt. Das
// Skript liest nur den Diff über die GitHub-API.

const MARKER = "<!-- vivawest-pr-check -->";

// Erwartete Checks (Job-Namen aus tests.yml und validate.yml)
const REQUIRED_CHECKS = ["pytest", "Hassfest", "HACS"];

// Domains, die im Projekt ohnehin vorkommen
const KNOWN_DOMAINS = [
  "kundenportal.vivawest.de",
  "github.com",
  "my.home-assistant.io",
  "img.shields.io",
  "hacs.xyz",
  "www.home-assistant.io",
  "developers.home-assistant.io",
  "127.0.0.1",
  "localhost",
];

// Dateien, in denen Zugangsdaten verarbeitet werden
const SENSITIVE_FILES = {
  "custom_components/vivawest/api.py": "Login und Portal-Anfragen",
  "custom_components/vivawest/config_flow.py": "Eingabe von E-Mail und Passwort",
  "custom_components/vivawest/diagnostics.py": "Schwärzung von Zugangsdaten in der Diagnose",
  "custom_components/vivawest/__init__.py": "HTTP-Session und Einrichtung",
};

// Auffällige Muster in hinzugefügten Python-Zeilen
const SUSPICIOUS_PATTERNS = [
  [/\bsubprocess\b|\bos\.system\b|\bos\.popen\b/, "startet externe Prozesse"],
  [/\beval\s*\(|\bexec\s*\(|\b__import__\s*\(|\bcompile\s*\(/, "führt dynamischen Code aus"],
  [/\bbase64\b|\bcodecs\.decode\b|\bzlib\.decompress\b/, "dekodiert Daten (kann Code verschleiern)"],
  [/\bimport\s+socket\b|\bsocket\.socket\b/, "öffnet direkte Netzwerkverbindungen"],
  [/\bpickle\b|\bmarshal\b/, "deserialisiert Objekte"],
];

const URL_RE = /https?:\/\/([a-z0-9.-]+)/gi;

function md(text) {
  return String(text).replace(/[`|<>]/g, (c) => `\\${c}`);
}

function addedLines(patch) {
  if (!patch) return [];
  return patch
    .split("\n")
    .filter((l) => l.startsWith("+") && !l.startsWith("+++"))
    .map((l) => l.slice(1));
}

function analyse(files) {
  const findings = [];

  for (const f of files) {
    if (SENSITIVE_FILES[f.filename]) {
      findings.push(`\`${f.filename}\` geändert: ${SENSITIVE_FILES[f.filename]}`);
    }
    if (f.filename.startsWith(".github/")) {
      findings.push(`\`${md(f.filename)}\` geändert: GitHub-Workflows oder -Skripte`);
    }
    if (f.filename === "custom_components/vivawest/manifest.json") {
      const req = addedLines(f.patch).some((l) => /"requirements"|^\s*"[^"]+[=<>~]=/.test(l));
      if (req) findings.push("`manifest.json`: Python-Pakete geändert, die bei jedem Nutzer installiert werden");
    }
    if (f.filename === "hacs.json") {
      findings.push("`hacs.json` geändert: Installation über Marketplace/HACS");
    }
    if (f.status === "added" && /\.(so|pyd|dll|exe|bin|whl|zip)$/i.test(f.filename)) {
      findings.push(`Binärdatei hinzugefügt: \`${md(f.filename)}\``);
    }
    if (f.filename.endsWith(".py") && f.patch === undefined) {
      findings.push(`\`${md(f.filename)}\`: Diff zu groß für die automatische Prüfung, bitte von Hand ansehen`);
    }

    const lines = addedLines(f.patch);
    const domains = new Set();
    for (const line of lines) {
      for (const m of line.matchAll(URL_RE)) {
        const host = m[1].toLowerCase();
        if (!KNOWN_DOMAINS.some((d) => host === d || host.endsWith(`.${d}`))) domains.add(host);
      }
    }
    for (const host of domains) {
      findings.push(`Neue Domain \`${md(host)}\` in \`${md(f.filename)}\``);
    }

    if (f.filename.endsWith(".py")) {
      for (const [re, why] of SUSPICIOUS_PATTERNS) {
        if (lines.some((l) => re.test(l))) findings.push(`\`${md(f.filename)}\` ${why}`);
      }
    }
  }
  return findings;
}

async function checkStatus(github, owner, repo, sha) {
  const runs = await github.paginate(github.rest.checks.listForRef, {
    owner,
    repo,
    ref: sha,
    per_page: 100,
  });
  // Pro Name den jüngsten Lauf nehmen
  const latest = {};
  for (const r of runs) {
    const prev = latest[r.name];
    if (!prev || new Date(r.started_at) > new Date(prev.started_at)) latest[r.name] = r;
  }
  return REQUIRED_CHECKS.map((name) => {
    const r = latest[name];
    if (!r) return { name, state: "pending", text: "noch nicht gestartet" };
    if (r.status !== "completed") return { name, state: "pending", text: "läuft" };
    if (r.conclusion === "success") return { name, state: "success", text: "bestanden" };
    if (r.conclusion === "skipped" || r.conclusion === "neutral")
      return { name, state: "pending", text: r.conclusion };
    return { name, state: "failure", text: r.conclusion };
  });
}

async function findPullRequests(github, context) {
  const { owner, repo } = context.repo;
  if (context.eventName === "pull_request_target") {
    return [context.payload.pull_request];
  }
  // workflow_run: bei Forks ist pull_requests leer, daher über den Commit suchen
  const sha = context.payload.workflow_run.head_sha;
  const open = await github.paginate(github.rest.pulls.list, { owner, repo, state: "open", per_page: 100 });
  return open.filter((pr) => pr.head.sha === sha);
}

function render(pr, findings, checks) {
  const failed = checks.some((c) => c.state === "failure");
  const pending = checks.some((c) => c.state === "pending");

  let verdict;
  if (failed) verdict = "❌ **Nicht mergen:** Mindestens ein Check ist fehlgeschlagen.";
  else if (findings.length) verdict = "⚠️ **Genau ansehen:** Der PR ändert sicherheitsrelevante Stellen.";
  else if (pending) verdict = "⏳ **Noch offen:** Die Checks laufen noch. Bisher keine Auffälligkeiten.";
  else verdict = "✅ **Unauffällig:** Alle Checks bestanden, keine riskanten Änderungen gefunden.";

  const icon = { success: "✅", failure: "❌", pending: "⏳" };
  const checkLines = checks.map((c) => `- ${icon[c.state]} ${c.name}: ${c.text}`).join("\n");
  const findingLines = findings.length
    ? findings.map((f) => `- ${f}`).join("\n")
    : "- Keine";

  return `${MARKER}
## Automatische PR-Prüfung

${verdict}

**Checks**
${checkLines}

**Auffälligkeiten**
${findingLines}

<sub>Geprüft: \`${pr.head.sha.slice(0, 7)}\`. Die Prüfung sucht nach typischen Risiken (Zugangsdaten, neue Domains, Pakete, Workflows) und ersetzt keine Review. Der Code aus dem PR wird dabei nicht ausgeführt.</sub>`;
}

module.exports = async ({ github, context, core }) => {
  const { owner, repo } = context.repo;
  const prs = await findPullRequests(github, context);
  if (!prs.length) {
    core.info("Kein offener PR zu diesem Lauf.");
    return;
  }

  for (const pr of prs) {
    const files = await github.paginate(github.rest.pulls.listFiles, {
      owner,
      repo,
      pull_number: pr.number,
      per_page: 100,
    });
    const findings = analyse(files);
    const checks = await checkStatus(github, owner, repo, pr.head.sha);
    const body = render(pr, findings, checks);

    const comments = await github.paginate(github.rest.issues.listComments, {
      owner,
      repo,
      issue_number: pr.number,
      per_page: 100,
    });
    const own = comments.find((c) => c.user.type === "Bot" && c.body.includes(MARKER));
    if (own) {
      if (own.body !== body) {
        await github.rest.issues.updateComment({ owner, repo, comment_id: own.id, body });
      }
    } else {
      await github.rest.issues.createComment({ owner, repo, issue_number: pr.number, body });
    }
    core.info(`PR #${pr.number}: ${findings.length} Auffälligkeiten`);
  }
};

module.exports.analyse = analyse;
module.exports.render = render;
