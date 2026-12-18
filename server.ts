import express from 'express';
import {spawn} from 'child_process';
import fs from 'fs';
import path from 'path';
import {fileURLToPath} from 'url';
import {createServer as createViteServer} from 'vite';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const PYTHON_PROJECT_DIR = path.resolve(__dirname, 'Smart_File_Organizer');
const BRIDGE_SCRIPT = path.resolve(PYTHON_PROJECT_DIR, 'scripts', 'workbench_bridge.py');

function runPythonBridge(payload: Record<string, unknown>): Promise<Record<string, unknown>> {
  return new Promise((resolve, reject) => {
    const proc = spawn('python3', [BRIDGE_SCRIPT], {
      cwd: PYTHON_PROJECT_DIR,
      stdio: ['pipe', 'pipe', 'pipe'],
    });

    let stdout = '';
    let stderr = '';
    proc.stdout.on('data', (chunk) => {
      stdout += chunk.toString();
    });
    proc.stderr.on('data', (chunk) => {
      stderr += chunk.toString();
    });

    proc.on('error', (err) => reject(err));
    proc.on('close', (code) => {
      if (code !== 0 && !stdout.trim()) {
        reject(new Error(stderr || `Python bridge exited with code ${code}`));
        return;
      }
      try {
        resolve(JSON.parse(stdout));
      } catch (err) {
        reject(new Error(`Invalid JSON from Python bridge: ${String(err)} | ${stderr}`));
      }
    });

    proc.stdin.write(JSON.stringify(payload));
    proc.stdin.end();
  });
}

function listProjectFiles(dir: string, root: string): Array<{path: string; size: number; ext: string}> {
  const results: Array<{path: string; size: number; ext: string}> = [];
  if (!fs.existsSync(dir)) return results;

  const entries = fs.readdirSync(dir, {withFileTypes: true});
  for (const entry of entries) {
    if (entry.name === '__pycache__' || entry.name === '.git' || entry.name === '.venv') {
      continue;
    }
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...listProjectFiles(full, root));
    } else if (entry.isFile()) {
      const stat = fs.statSync(full);
      results.push({
        path: path.relative(root, full).replace(/\\/g, '/'),
        size: stat.size,
        ext: path.extname(entry.name).toLowerCase(),
      });
    }
  }
  return results.sort((a, b) => a.path.localeCompare(b.path));
}

async function startServer() {
  const app = express();
  app.use(express.json({limit: '2mb'}));

  app.get('/api/workbench/state', async (_req, res) => {
    try {
      const data = await runPythonBridge({action: 'state'});
      res.json(data);
    } catch (err) {
      res.status(500).json({ok: false, error: err instanceof Error ? err.message : String(err)});
    }
  });

  app.post('/api/workbench/scan', async (_req, res) => {
    try {
      const data = await runPythonBridge({action: 'scan'});
      res.json(data);
    } catch (err) {
      res.status(500).json({ok: false, error: err instanceof Error ? err.message : String(err)});
    }
  });

  app.post('/api/workbench/add-file', async (req, res) => {
    try {
      const filename = String(req.body?.filename || '').trim();
      const content = String(req.body?.content || '');
      if (!filename) {
        res.status(400).json({ok: false, error: 'Filename is required.'});
        return;
      }
      const safeName = path.basename(filename).replace(/[<>:"/\\|?*\x00-\x1f]/g, '_');
      const data = await runPythonBridge({action: 'add_file', filename: safeName, content});
      res.json(data);
    } catch (err) {
      res.status(500).json({ok: false, error: err instanceof Error ? err.message : String(err)});
    }
  });

  app.post('/api/workbench/apply', async (req, res) => {
    try {
      const items = Array.isArray(req.body?.items) ? req.body.items : [];
      const data = await runPythonBridge({action: 'apply', items});
      res.json(data);
    } catch (err) {
      res.status(500).json({ok: false, error: err instanceof Error ? err.message : String(err)});
    }
  });

  app.post('/api/workbench/undo', async (req, res) => {
    try {
      const opId = Number(req.body?.op_id);
      if (!Number.isInteger(opId) || opId <= 0) {
        res.status(400).json({ok: false, error: 'Valid operation ID is required.'});
        return;
      }
      const data = await runPythonBridge({action: 'undo', op_id: opId});
      res.json(data);
    } catch (err) {
      res.status(500).json({ok: false, error: err instanceof Error ? err.message : String(err)});
    }
  });

  app.post('/api/workbench/search', async (req, res) => {
    try {
      const query = String(req.body?.query || '');
      const fileType = req.body?.file_type ? String(req.body.file_type) : null;
      const data = await runPythonBridge({action: 'search', query, file_type: fileType});
      res.json(data);
    } catch (err) {
      res.status(500).json({ok: false, error: err instanceof Error ? err.message : String(err)});
    }
  });

  app.post('/api/workbench/reset', async (_req, res) => {
    try {
      const data = await runPythonBridge({action: 'reset'});
      res.json(data);
    } catch (err) {
      res.status(500).json({ok: false, error: err instanceof Error ? err.message : String(err)});
    }
  });

  app.get('/api/project/files', (_req, res) => {
    try {
      const files = listProjectFiles(PYTHON_PROJECT_DIR, PYTHON_PROJECT_DIR);
      res.json({ok: true, root: 'Smart_File_Organizer', files});
    } catch (err) {
      res.status(500).json({ok: false, error: err instanceof Error ? err.message : String(err)});
    }
  });

  app.get('/api/project/file', (req, res) => {
    try {
      const rel = String(req.query.path || '');
      const resolved = path.resolve(PYTHON_PROJECT_DIR, rel);
      if (!resolved.startsWith(PYTHON_PROJECT_DIR + path.sep)) {
        res.status(403).json({ok: false, error: 'Access outside Smart_File_Organizer is forbidden.'});
        return;
      }
      if (!fs.existsSync(resolved) || !fs.statSync(resolved).isFile()) {
        res.status(404).json({ok: false, error: 'File not found.'});
        return;
      }
      if (path.extname(resolved).toLowerCase() === '.ico') {
        res.json({ok: true, path: rel, content: '[Binary Windows ICO asset]'});
        return;
      }
      const content = fs.readFileSync(resolved, 'utf-8');
      res.json({ok: true, path: rel, content});
    } catch (err) {
      res.status(500).json({ok: false, error: err instanceof Error ? err.message : String(err)});
    }
  });

  app.post('/api/project/run-tests', (_req, res) => {
    const proc = spawn(
      'python3',
      ['-m', 'unittest', 'discover', '-s', 'tests', '-t', '.', '-v'],
      {
        cwd: PYTHON_PROJECT_DIR,
        env: {...process.env, PYTHONPATH: PYTHON_PROJECT_DIR},
      },
    );
    let output = '';
    proc.stdout.on('data', (d) => {
      output += d.toString();
    });
    proc.stderr.on('data', (d) => {
      output += d.toString();
    });
    proc.on('close', (code) => {
      res.json({ok: code === 0, exitCode: code, output});
    });
  });

  if (process.env.NODE_ENV !== 'production') {
    const vite = await createViteServer({
      server: {middlewareMode: true},
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(__dirname, 'dist');
    app.use(express.static(distDir));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  app.listen(3000, '0.0.0.0', () => {
    console.log('Smart File Organizer Companion Workbench running on http://0.0.0.0:3000');
  });
}

startServer();
