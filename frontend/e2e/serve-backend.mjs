// Cross-platform launcher for the Playwright webServer: starts the real Starlette backend
// (which serves the built frontend from frontend/dist) in a hermetic configuration.
//   - AQ_OFFLINE=1        -> calibrated city data, no network calls
//   - no Gemini / Vertex  -> deterministic local assistant engine
//   - temp SQLite DB_PATH -> every run starts from an empty database
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const port = process.env.E2E_PORT ?? '8123';

if (!existsSync(join(repoRoot, 'frontend', 'dist', 'index.html'))) {
  console.error('frontend/dist is missing: run `npm run build` before `npm run e2e`.');
  process.exit(1);
}

/** Explicit override, then the repo virtualenv (Windows / POSIX), then the PATH interpreter (CI). */
function findPython() {
  if (process.env.E2E_PYTHON) return process.env.E2E_PYTHON;
  const candidates = [join(repoRoot, '.venv', 'Scripts', 'python.exe'), join(repoRoot, '.venv', 'bin', 'python')];
  return candidates.find((p) => existsSync(p)) ?? (process.platform === 'win32' ? 'python' : 'python3');
}

const dataDir = mkdtempSync(join(tmpdir(), 'uaqa-e2e-'));
const env = { ...process.env };
for (const key of ['GEMINI_API_KEY', 'GOOGLE_API_KEY', 'GOOGLE_GENAI_USE_VERTEXAI', 'GOOGLE_CLOUD_PROJECT', 'ALLOWED_ORIGINS']) {
  delete env[key];
}
Object.assign(env, {
  AQ_OFFLINE: '1',
  STORAGE_BACKEND: 'sqlite',
  DB_PATH: join(dataDir, 'e2e.db'),
  // The whole suite runs from one IP; keep the limiter out of the way of functional tests.
  RATE_LIMIT_PER_MINUTE: '10000',
  CHAT_RATE_LIMIT_PER_MINUTE: '10000',
  PYTHONUNBUFFERED: '1',
});

const child = spawn(
  findPython(),
  ['-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', port, '--log-level', 'warning'],
  { cwd: repoRoot, env, stdio: 'inherit' },
);

const cleanup = () => {
  try {
    rmSync(dataDir, { recursive: true, force: true });
  } catch {
    // The DB file can still be locked on Windows for a moment; the OS temp dir is cleaned eventually.
  }
};

for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) {
  process.on(signal, () => child.kill());
}
child.on('exit', (code, signal) => {
  cleanup();
  process.exit(code ?? (signal ? 1 : 0));
});
child.on('error', (err) => {
  console.error(`Could not start the backend: ${err.message}`);
  cleanup();
  process.exit(1);
});
