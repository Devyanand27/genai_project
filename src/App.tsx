import React, {useCallback, useEffect, useMemo, useState} from 'react';
import {
  Check,
  Copy,
  FileText,
  FolderOpen,
  History,
  LayoutDashboard,
  Moon,
  Play,
  RotateCcw,
  ScanLine,
  Search,
  Settings2,
  Sun,
  X,
} from 'lucide-react';
import type {PlanItem, ProjectFileEntry, SearchHit, WorkbenchState} from './types';

type SectionId =
  | 'dashboard'
  | 'organization'
  | 'duplicates'
  | 'search'
  | 'history'
  | 'project';

const NAV_ITEMS: Array<{id: SectionId; label: string; icon: React.ComponentType<{className?: string}>}> = [
  {id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard},
  {id: 'organization', label: 'Organization Preview', icon: FolderOpen},
  {id: 'duplicates', label: 'Duplicate Check', icon: Copy},
  {id: 'search', label: 'Local Search', icon: Search},
  {id: 'history', label: 'History & Undo', icon: History},
  {id: 'project', label: 'Project Files & Tests', icon: FileText},
];

const CATEGORIES_BY_TYPE: Record<string, string[]> = {
  video: ['Education', 'Travel', 'Personal', 'Screen Recordings', 'Presentations', 'Other'],
  image: [
    'Nature', 'Landscapes', 'Mountains', 'Animals', 'Food', 'People',
    'Architecture', 'Vehicles', 'Screenshots', 'Documents', 'Receipts',
    'Technology', 'Art', 'Travel', 'Products', 'Other',
  ],
  audio: ['Meetings', 'Lectures', 'Interviews', 'Voice Notes', 'Recordings', 'Other'],
  code: ['Python', 'JavaScript_TypeScript', 'Web_Frontend', 'SQL_Database', 'Shell_Scripts', 'Systems_Code', 'Other'],
  text: ['Templates', 'Configurations', 'Data_Files', 'Logs', 'Notes', 'Assignments', 'Invoices', 'Reports'],
  document: [
    'Assignments', 'Research Papers', 'Reports', 'Invoices', 'Receipts',
    'Presentations', 'Notes', 'Resumes', 'Certificates', 'Contracts', 'Books', 'Other',
  ],
  archive: ['Archives'],
  binary: ['Binary_Files'],
  folder: ['Projects'],
};

const TYPE_FOLDER_MAP: Record<string, string> = {
  video: 'Videos',
  image: 'Images',
  audio: 'Audio',
  code: 'Code',
  document: 'Documents',
  text: 'Text_And_Data',
  archive: 'Archives',
  binary: 'Other_Files',
  folder: 'Projects',
};

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${kb.toFixed(1)} KB`;
  return `${(kb / 1024).toFixed(1)} MB`;
}

export default function App() {
  const [dark, setDark] = useState(false);
  const [activeSection, setActiveSection] = useState<SectionId>('dashboard');
  const [state, setState] = useState<WorkbenchState | null>(null);
  const [editablePlan, setEditablePlan] = useState<PlanItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [notice, setNotice] = useState<{kind: 'info' | 'error' | 'success'; text: string} | null>(null);

  const [newFilename, setNewFilename] = useState('study_notes.tmt');
  const [newContent, setNewContent] = useState(
    'Template: Neural Compression Study Notes\nTopics: neural compression, quantization, and model pruning benchmarks.\n',
  );
  const [expandedPreviewPath, setExpandedPreviewPath] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState('neural compression');
  const [searchType, setSearchType] = useState<string>('all');
  const [searchResults, setSearchResults] = useState<SearchHit[]>([]);

  const [projectFiles, setProjectFiles] = useState<ProjectFileEntry[]>([]);
  const [selectedDocPath, setSelectedDocPath] = useState<string>('README.md');
  const [selectedFileContent, setSelectedFileContent] = useState<string>('');
  const [testOutput, setTestOutput] = useState<string>('');

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
  }, [dark]);

  const syncFromPayload = useCallback((payload: {state?: WorkbenchState}) => {
    if (payload.state) {
      setState(payload.state);
      setEditablePlan(payload.state.plan.map((item) => ({...item})));
    }
  }, []);

  const fetchState = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/workbench/state');
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || 'Failed to load workbench state.');
      syncFromPayload(data);
    } catch (err) {
      setNotice({kind: 'error', text: err instanceof Error ? err.message : String(err)});
    } finally {
      setLoading(false);
    }
  }, [syncFromPayload]);

  const fetchProjectFiles = useCallback(async () => {
    try {
      const res = await fetch('/api/project/files');
      const data = await res.json();
      if (data.ok && Array.isArray(data.files)) {
        setProjectFiles(data.files);
      }
    } catch {
      // Loaded when user switches tabs
    }
  }, []);

  const loadProjectFile = useCallback(async (filePath: string) => {
    setSelectedDocPath(filePath);
    try {
      const res = await fetch(`/api/project/file?path=${encodeURIComponent(filePath)}`);
      const data = await res.json();
      setSelectedFileContent(data.ok ? data.content : data.error || 'Could not load file.');
    } catch (err) {
      setSelectedFileContent(String(err));
    }
  }, []);

  useEffect(() => {
    fetchState();
    fetchProjectFiles();
    loadProjectFile('README.md');
  }, [fetchState, fetchProjectFiles, loadProjectFile]);

  const handleScan = async () => {
    setBusyAction('scan');
    setNotice(null);
    try {
      const res = await fetch('/api/workbench/scan', {method: 'POST'});
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || 'Scan failed.');
      syncFromPayload(data);
      setNotice({
        kind: 'success',
        text: `Scanned ${data.scanned} item(s) (${data.files_count} standalone files, ${data.folders_count || 0} intact folder(s)).`,
      });
      setActiveSection('organization');
    } catch (err) {
      setNotice({kind: 'error', text: err instanceof Error ? err.message : String(err)});
    } finally {
      setBusyAction(null);
    }
  };

  const handleAddSampleFile = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusyAction('add');
    setNotice(null);
    try {
      const res = await fetch('/api/workbench/add-file', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({filename: newFilename, content: newContent}),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || 'Could not add file.');
      syncFromPayload(data);
      setNotice({kind: 'info', text: `Added '${data.added}' to Sandbox Inbox. Click Scan Inbox to analyze its content.`});
    } catch (err) {
      setNotice({kind: 'error', text: err instanceof Error ? err.message : String(err)});
    } finally {
      setBusyAction(null);
    }
  };

  const handleApplyApproved = async () => {
    const approved = editablePlan.filter((i) => i.selected);
    if (approved.length === 0) {
      setNotice({kind: 'error', text: 'Select at least one Move checkbox before applying. Unapproved items stay in Inbox.'});
      return;
    }
    setBusyAction('apply');
    setNotice(null);
    try {
      const res = await fetch('/api/workbench/apply', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({items: editablePlan}),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || 'Apply failed.');
      syncFromPayload(data);
      setNotice({
        kind: 'success',
        text: `Batch ${data.report.batch_id}: moved ${data.report.succeeded} item(s), kept ${data.report.skipped} unapproved item(s) in Inbox.`,
      });
    } catch (err) {
      setNotice({kind: 'error', text: err instanceof Error ? err.message : String(err)});
    } finally {
      setBusyAction(null);
    }
  };

  const handleUndo = async (opId: number) => {
    setBusyAction(`undo-${opId}`);
    setNotice(null);
    try {
      const res = await fetch('/api/workbench/undo', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({op_id: opId}),
      });
      const data = await res.json();
      syncFromPayload(data);
      setNotice({kind: data.ok ? 'success' : 'error', text: data.message});
    } catch (err) {
      setNotice({kind: 'error', text: err instanceof Error ? err.message : String(err)});
    } finally {
      setBusyAction(null);
    }
  };

  const handleSearch = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    setBusyAction('search');
    try {
      const res = await fetch('/api/workbench/search', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          query: searchQuery,
          file_type: searchType === 'all' ? null : searchType,
        }),
      });
      const data = await res.json();
      if (data.ok) setSearchResults(data.results || []);
    } catch (err) {
      setNotice({kind: 'error', text: err instanceof Error ? err.message : String(err)});
    } finally {
      setBusyAction(null);
    }
  };

  const handleResetSandbox = async () => {
    setBusyAction('reset');
    setNotice(null);
    try {
      const res = await fetch('/api/workbench/reset', {method: 'POST'});
      const data = await res.json();
      if (data.ok) {
        syncFromPayload(data);
        setSearchResults([]);
        setNotice({kind: 'info', text: 'Sandbox reset to fresh video, image, audio, code, .tmt, .zip, and intact folder samples.'});
      }
    } catch (err) {
      setNotice({kind: 'error', text: err instanceof Error ? err.message : String(err)});
    } finally {
      setBusyAction(null);
    }
  };

  const handleRunPythonTests = async () => {
    setBusyAction('tests');
    try {
      const res = await fetch('/api/project/run-tests', {method: 'POST'});
      const data = await res.json();
      setTestOutput(data.output || 'No output received.');
    } catch (err) {
      setTestOutput(String(err));
    } finally {
      setBusyAction(null);
    }
  };

  const updatePlanItem = (index: number, patch: Partial<PlanItem>) => {
    setEditablePlan((prev) =>
      prev.map((item, idx) => {
        if (idx !== index) return item;
        const updated = {...item, ...patch};
        const lockedAsIs = updated.item_kind === 'folder' || updated.file_type === 'archive';
        if (lockedAsIs) {
          updated.allow_rename = false;
          return updated;
        }
        if (patch.allow_rename !== undefined) {
          const dir = item.proposed_destination.substring(0, item.proposed_destination.lastIndexOf('/'));
          const activeName = patch.allow_rename ? updated.suggested_name : updated.original_name;
          updated.proposed_destination = `${dir}/${activeName}`;
        }
        if (patch.suggested_name !== undefined) {
          updated.allow_rename = true;
          const dir = item.proposed_destination.substring(0, item.proposed_destination.lastIndexOf('/'));
          updated.proposed_destination = `${dir}/${patch.suggested_name}`;
        }
        if (patch.category !== undefined && state) {
          const safeCat = patch.category.replace(/\s+/g, '_');
          const typeFolder = TYPE_FOLDER_MAP[item.file_type] || 'Other_Files';
          const activeName = updated.allow_rename ? updated.suggested_name : updated.original_name;
          updated.cluster_label = '';
          updated.proposed_destination = `${state.organized_path}/${typeFolder}/${safeCat}/${activeName}`;
        }
        return updated;
      }),
    );
  };

  const activeTitle = useMemo(
    () => NAV_ITEMS.find((n) => n.id === activeSection)?.label || 'Dashboard',
    [activeSection],
  );

  return (
    <div className="min-h-screen flex bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100">
      <aside className="w-64 shrink-0 border-r border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 flex flex-col">
        <div className="px-5 py-5 border-b border-slate-200 dark:border-slate-800">
          <h1 className="text-base font-bold tracking-tight text-slate-900 dark:text-slate-100">
            Smart File Organizer
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Local SLM · CLIP · Whisper
          </p>
        </div>

        <nav className="flex-1 p-3 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeSection === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setActiveSection(item.id)}
                className={`w-full flex items-center gap-3 px-3 py-2.5 text-sm font-medium rounded-lg transition-colors whitespace-nowrap shrink-0 ${
                  active
                    ? 'bg-blue-600 text-white'
                    : 'text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="p-4 border-t border-slate-200 dark:border-slate-800 space-y-2">
          <button
            onClick={() => setDark((d) => !d)}
            className="w-full flex items-center justify-between px-3 py-2 text-xs font-medium rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
          >
            <span>{dark ? 'Switch to Light Mode' : 'Switch to Dark Mode'}</span>
            {dark ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
          </button>
          <button
            onClick={handleResetSandbox}
            disabled={busyAction !== null}
            className="w-full flex items-center justify-between px-3 py-2 text-xs font-medium rounded-lg border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors disabled:opacity-50"
          >
            <span>Reset Sandbox</span>
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 px-8 border-b border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 flex items-center justify-between gap-8 shrink-0">
          <div className="flex items-center gap-2 text-sm text-slate-500 dark:text-slate-400 truncate">
            <span>Smart File Organizer</span>
            <span aria-hidden="true">/</span>
            <span className="font-semibold text-slate-900 dark:text-slate-100">{activeTitle}</span>
          </div>
          <div className="flex items-center gap-3 shrink-0">
            <button
              onClick={handleScan}
              disabled={busyAction !== null}
              className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg bg-blue-600 text-white hover:bg-blue-700 transition-colors whitespace-nowrap shrink-0 disabled:opacity-60"
            >
              <ScanLine className="w-4 h-4" />
              <span>{busyAction === 'scan' ? 'Scanning...' : 'Scan Inbox'}</span>
            </button>
          </div>
        </header>

        <main className="flex-1 p-8 max-w-6xl w-full mx-auto space-y-6">
          {notice && (
            <div
              role="status"
              className={`flex items-center justify-between gap-4 px-4 py-3 rounded-lg border text-sm ${
                notice.kind === 'error'
                  ? 'bg-red-50 dark:bg-red-950/40 border-red-200 dark:border-red-900 text-red-800 dark:text-red-200'
                  : notice.kind === 'success'
                    ? 'bg-emerald-50 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-900 text-emerald-800 dark:text-emerald-200'
                    : 'bg-slate-100 dark:bg-slate-900 border-slate-200 dark:border-slate-800 text-slate-800 dark:text-slate-200'
              }`}
            >
              <span>{notice.text}</span>
              <button onClick={() => setNotice(null)} aria-label="Dismiss notice" className="p-1 hover:opacity-70">
                <X className="w-4 h-4" />
              </button>
            </div>
          )}

          {loading && !state ? (
            <div className="grid grid-cols-4 gap-4">
              {[1, 2, 3, 4].map((n) => (
                <div key={n} className="h-28 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 animate-pulse" />
              ))}
            </div>
          ) : (
            <>
              {activeSection === 'dashboard' && state && (
                <div className="space-y-6">
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                    <div className="p-5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                      <div className="text-xs font-medium text-slate-500 dark:text-slate-400">Indexed Items</div>
                      <div className="text-2xl font-bold mt-2 font-mono tabular-nums">{state.stats.total_files}</div>
                      <div className="text-xs text-slate-500 dark:text-slate-400 mt-1">Files and intact folders</div>
                    </div>
                    <div className="p-5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                      <div className="text-xs font-medium text-slate-500 dark:text-slate-400">Organized Items</div>
                      <div className="text-2xl font-bold mt-2 font-mono tabular-nums">{state.stats.organized_files}</div>
                      <div className="text-xs text-slate-500 dark:text-slate-400 mt-1">Approved moves applied</div>
                    </div>
                    <div className="p-5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                      <div className="text-xs font-medium text-slate-500 dark:text-slate-400">Awaiting Approval</div>
                      <div className="text-2xl font-bold mt-2 font-mono tabular-nums">{state.stats.pending_suggestions}</div>
                      <div className="text-xs text-slate-500 dark:text-slate-400 mt-1">Ready in preview table</div>
                    </div>
                    <div className="p-5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                      <div className="text-xs font-medium text-slate-500 dark:text-slate-400">Exact Duplicates</div>
                      <div className="text-2xl font-bold mt-2 font-mono tabular-nums">{state.stats.exact_duplicate_groups}</div>
                      <div className="text-xs text-slate-500 dark:text-slate-400 mt-1">SHA-256 matches</div>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-stretch">
                    <div className="p-6 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 flex flex-col justify-between space-y-4">
                      <div>
                        <h2 className="text-base font-semibold">Live Sandbox Folders</h2>
                        <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
                          Runs directly against the Python modules. Subfolders and .zip archives stay completely intact as-is.
                        </p>
                      </div>
                      <div className="space-y-4 text-xs font-mono">
                        <div>
                          <div className="text-slate-500 dark:text-slate-400 mb-1">
                            Inbox ({state.inbox_path}) · {state.inbox_files.length} item(s)
                          </div>
                          <div className="py-2 px-3 rounded bg-slate-50 dark:bg-slate-950 max-h-36 overflow-auto space-y-1">
                            {state.inbox_files.length === 0
                              ? 'Inbox is empty.'
                              : state.inbox_files.map((f) => <div key={f}>{f}</div>)}
                          </div>
                        </div>
                        <div>
                          <div className="text-slate-500 dark:text-slate-400 mb-1">
                            Organized ({state.organized_path}) · {state.organized_files.length} item(s)
                          </div>
                          <div className="py-2 px-3 rounded bg-slate-50 dark:bg-slate-950 max-h-36 overflow-auto space-y-1">
                            {state.organized_files.length === 0
                              ? 'No organized items yet. Scan Inbox and approve moves.'
                              : state.organized_files.map((f) => <div key={f}>{f}</div>)}
                          </div>
                        </div>
                      </div>
                    </div>

                    <form
                      onSubmit={handleAddSampleFile}
                      className="p-6 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 space-y-4"
                    >
                      <div>
                        <h2 className="text-base font-semibold">Create Sample File in Sandbox Inbox</h2>
                        <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
                          Add any code, .tmt, .txt, or config file to inspect how the SLM reads and clusters its content.
                        </p>
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">Filename</label>
                        <input
                          type="text"
                          value={newFilename}
                          onChange={(e) => setNewFilename(e.target.value)}
                          className="w-full px-3 py-2 text-sm font-mono rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">File Content</label>
                        <textarea
                          rows={4}
                          value={newContent}
                          onChange={(e) => setNewContent(e.target.value)}
                          className="w-full px-3 py-2 text-sm font-mono rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950"
                        />
                      </div>
                      <button
                        type="submit"
                        disabled={busyAction !== null}
                        className="px-4 py-2 text-sm font-medium rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                      >
                        Add File to Inbox
                      </button>
                    </form>
                  </div>

                  <div className="p-6 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 space-y-4">
                    <div>
                      <h2 className="text-base font-semibold">Offline Local Models (Zero API Keys)</h2>
                      <p className="text-sm text-slate-600 dark:text-slate-400">
                        {state.system.os_name} · Python {state.system.python_version} · {state.system.cpu_count} CPUs · Budget {state.system.max_model_budget_mb} MB
                      </p>
                    </div>
                    <div className="overflow-x-auto">
                      <table className="w-full text-sm text-left border-collapse">
                        <thead>
                          <tr className="border-b border-slate-200 dark:border-slate-800 text-xs text-slate-500 dark:text-slate-400">
                            <th className="py-2.5 pr-4 font-medium">Model</th>
                            <th className="py-2.5 px-4 font-medium">Role</th>
                            <th className="py-2.5 px-4 font-medium text-right">Size</th>
                            <th className="py-2.5 pl-4 font-medium">Status</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                          {Object.entries(state.models).map(([key, mod]) => (
                            <tr key={key} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                              <td className="py-3 pr-4 font-mono text-xs">{mod.repo_id}</td>
                              <td className="py-3 px-4 text-slate-600 dark:text-slate-300">{mod.purpose}</td>
                              <td className="py-3 px-4 text-right font-mono tabular-nums text-xs">~{mod.approx_size_mb} MB</td>
                              <td className="py-3 pl-4 text-xs">{mod.message}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              )}

              {activeSection === 'organization' && (
                <div className="p-6 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-4">
                    <div>
                      <h2 className="text-base font-semibold">Content Preview &amp; Approval</h2>
                      <p className="text-sm text-slate-600 dark:text-slate-400">
                        Inspect extracted content first. Folders and .zip archives stay as-is; unapproved items remain in Inbox.
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        onClick={() => setEditablePlan((p) => p.map((it) => ({...it, selected: true})))}
                        className="px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 whitespace-nowrap shrink-0"
                      >
                        Approve All Moves
                      </button>
                      <button
                        onClick={() =>
                          setEditablePlan((p) =>
                            p.map((it) => {
                              if (it.item_kind === 'folder' || it.file_type === 'archive') return it;
                              const dir = it.proposed_destination.substring(0, it.proposed_destination.lastIndexOf('/'));
                              return {...it, allow_rename: false, proposed_destination: `${dir}/${it.original_name}`};
                            }),
                          )
                        }
                        className="px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 whitespace-nowrap shrink-0"
                      >
                        Keep Original Names
                      </button>
                      <button
                        onClick={handleApplyApproved}
                        disabled={busyAction !== null}
                        className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium rounded-lg bg-emerald-600 text-white hover:bg-emerald-700 whitespace-nowrap shrink-0 disabled:opacity-50"
                      >
                        <Check className="w-3.5 h-3.5" />
                        <span>Apply Approved Changes</span>
                      </button>
                    </div>
                  </div>

                  {editablePlan.length === 0 ? (
                    <div className="py-12 text-center space-y-3 border border-dashed border-slate-200 dark:border-slate-800 rounded-lg">
                      <p className="text-sm text-slate-600 dark:text-slate-400">
                        No pending items in Inbox. Click Scan Inbox or Reset Sandbox to preview items.
                      </p>
                      <button
                        onClick={handleScan}
                        className="px-4 py-2 text-sm font-medium rounded-lg bg-blue-600 text-white hover:bg-blue-700"
                      >
                        Scan Inbox
                      </button>
                    </div>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-sm text-left border-collapse">
                        <thead>
                          <tr className="border-b border-slate-200 dark:border-slate-800 text-xs text-slate-500 dark:text-slate-400">
                            <th className="py-2.5 pr-3 font-medium">Move</th>
                            <th className="py-2.5 px-3 font-medium">Rename</th>
                            <th className="py-2.5 px-3 font-medium">Item &amp; Content Preview</th>
                            <th className="py-2.5 px-3 font-medium">Target Name</th>
                            <th className="py-2.5 px-3 font-medium">Category</th>
                            <th className="py-2.5 px-3 font-medium">Destination</th>
                            <th className="py-2.5 pl-3 font-medium text-right">Size</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                          {editablePlan.map((item, idx) => {
                            const cats = CATEGORIES_BY_TYPE[item.file_type] || ['Other'];
                            const lockedAsIs = item.item_kind === 'folder' || item.file_type === 'archive';
                            const expanded = expandedPreviewPath === item.original_path;
                            return (
                              <React.Fragment key={item.original_path}>
                                <tr className="hover:bg-slate-50 dark:hover:bg-slate-800/40 align-top">
                                  <td className="py-3 pr-3">
                                    <input
                                      type="checkbox"
                                      aria-label={`Approve moving ${item.original_name}`}
                                      checked={item.selected}
                                      onChange={(e) => updatePlanItem(idx, {selected: e.target.checked})}
                                      className="h-4 w-4 accent-blue-600 mt-0.5"
                                    />
                                  </td>
                                  <td className="py-3 px-3">
                                    <input
                                      type="checkbox"
                                      aria-label={`Allow renaming ${item.original_name}`}
                                      disabled={lockedAsIs}
                                      checked={lockedAsIs ? false : item.allow_rename}
                                      onChange={(e) => updatePlanItem(idx, {allow_rename: e.target.checked})}
                                      className="h-4 w-4 accent-emerald-600 mt-0.5 disabled:opacity-40"
                                    />
                                  </td>
                                  <td className="py-3 px-3 max-w-sm">
                                    <div className="font-medium">
                                      {item.item_kind === 'folder'
                                        ? `${item.original_name}/`
                                        : item.original_name}
                                    </div>
                                    <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                                      {item.item_kind === 'folder'
                                        ? 'Folder kept as-is'
                                        : item.file_type === 'archive'
                                          ? 'Zip kept as-is'
                                          : item.file_type}
                                      {' · '}conf {item.confidence.toFixed(2)}
                                      {item.cluster_label ? ` · Cluster: ${item.cluster_label}` : ''}
                                      {!item.selected ? ' · Stays in Inbox' : ''}
                                    </div>
                                    {item.content_preview && (
                                      <div className="mt-1.5">
                                        <div className="text-xs font-mono text-slate-600 dark:text-slate-300 bg-slate-50 dark:bg-slate-950 rounded px-2 py-1.5 line-clamp-2 whitespace-pre-wrap">
                                          {item.content_preview}
                                        </div>
                                        <button
                                          type="button"
                                          onClick={() => setExpandedPreviewPath(expanded ? null : item.original_path)}
                                          className="text-xs text-blue-600 dark:text-blue-400 hover:underline mt-1"
                                        >
                                          {expanded ? 'Hide full content' : 'Inspect full content'}
                                        </button>
                                      </div>
                                    )}
                                  </td>
                                  <td className="py-3 px-3">
                                    {lockedAsIs ? (
                                      <div className="text-xs font-mono text-slate-500 dark:text-slate-400 py-1.5">
                                        {item.original_name} (as-is)
                                      </div>
                                    ) : (
                                      <input
                                        type="text"
                                        disabled={!item.allow_rename}
                                        value={item.allow_rename ? item.suggested_name : item.original_name}
                                        onChange={(e) => updatePlanItem(idx, {suggested_name: e.target.value})}
                                        className="w-full min-w-[180px] px-2.5 py-1.5 text-xs font-mono rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 disabled:opacity-50"
                                      />
                                    )}
                                  </td>
                                  <td className="py-3 px-3">
                                    <select
                                      disabled={lockedAsIs}
                                      value={cats.includes(item.category) ? item.category : cats[0]}
                                      onChange={(e) => updatePlanItem(idx, {category: e.target.value})}
                                      className="px-2.5 py-1.5 text-xs rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 disabled:opacity-50"
                                    >
                                      {cats.map((c) => (
                                        <option key={c} value={c}>
                                          {c}
                                        </option>
                                      ))}
                                    </select>
                                  </td>
                                  <td className="py-3 px-3 font-mono text-xs text-slate-600 dark:text-slate-300 max-w-xs break-all">
                                    {!item.selected ? `Unchanged (${item.original_path})` : item.proposed_destination}
                                  </td>
                                  <td className="py-3 pl-3 text-right font-mono tabular-nums text-xs">
                                    {formatBytes(item.file_size)}
                                  </td>
                                </tr>
                                {expanded && item.content_preview && (
                                  <tr className="bg-slate-50/70 dark:bg-slate-950/60">
                                    <td colSpan={7} className="px-4 py-3">
                                      <div className="text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">
                                        Extracted Content — {item.original_name}
                                      </div>
                                      <pre className="text-xs font-mono text-slate-800 dark:text-slate-200 whitespace-pre-wrap max-h-48 overflow-auto p-3 rounded border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                                        {item.content_preview}
                                      </pre>
                                    </td>
                                  </tr>
                                )}
                              </React.Fragment>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              {activeSection === 'duplicates' && state && (
                <div className="p-6 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 space-y-4">
                  <div>
                    <h2 className="text-base font-semibold">Exact Duplicate Detection</h2>
                    <p className="text-sm text-slate-600 dark:text-slate-400">
                      Identifies SHA-256 identical files without automatically deleting anything.
                    </p>
                  </div>
                  {state.duplicates.length === 0 ? (
                    <div className="py-10 text-center text-sm text-slate-500 dark:text-slate-400 border border-dashed border-slate-200 dark:border-slate-800 rounded-lg">
                      No exact SHA-256 duplicates found among indexed files.
                    </div>
                  ) : (
                    <div className="space-y-4">
                      {state.duplicates.map((grp, gIdx) => (
                        <div key={gIdx} className="p-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 space-y-2">
                          <div className="text-sm font-semibold">
                            {grp.duplicate_type} — {grp.similarity_label}
                          </div>
                          <div className="divide-y divide-slate-200 dark:divide-slate-800">
                            {grp.files.map((f) => (
                              <div key={f.current_path} className="py-2 flex items-center justify-between gap-4 text-xs">
                                <span className="font-mono truncate">{f.current_path}</span>
                                <span className="font-mono tabular-nums text-slate-500 shrink-0">{formatBytes(f.file_size)}</span>
                              </div>
                            ))}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {activeSection === 'search' && (
                <div className="p-6 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 space-y-4">
                  <div>
                    <h2 className="text-base font-semibold">Local Search</h2>
                    <p className="text-sm text-slate-600 dark:text-slate-400">
                      Searches SQLite content previews and SLM (SmolLM2-360M-Instruct) embeddings locally.
                    </p>
                  </div>
                  <form onSubmit={handleSearch} className="flex flex-wrap gap-3">
                    <input
                      type="text"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Search by topic, code symbol, or filename..."
                      className="flex-1 min-w-[240px] px-3.5 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                    <select
                      value={searchType}
                      onChange={(e) => setSearchType(e.target.value)}
                      className="px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950"
                    >
                      <option value="all">All Types</option>
                      <option value="code">Code (.py, .js, .ts...)</option>
                      <option value="text">Text / .tmt / JSON / MD</option>
                      <option value="document">Documents</option>
                      <option value="image">Images</option>
                      <option value="audio">Audio</option>
                      <option value="video">Videos</option>
                      <option value="archive">Archives (.zip)</option>
                      <option value="folder">Folders</option>
                    </select>
                    <button
                      type="submit"
                      disabled={busyAction !== null}
                      className="px-4 py-2 text-sm font-medium rounded-lg bg-blue-600 text-white hover:bg-blue-700 whitespace-nowrap shrink-0"
                    >
                      Search Locally
                    </button>
                  </form>

                  <div className="divide-y divide-slate-200 dark:divide-slate-800">
                    {searchResults.length === 0 ? (
                      <p className="py-8 text-center text-sm text-slate-500 dark:text-slate-400">
                        Scan Inbox first, then search for &ldquo;neural compression&rdquo;, &ldquo;attendance&rdquo;, or &ldquo;meeting&rdquo;.
                      </p>
                    ) : (
                      searchResults.map((hit) => (
                        <div key={hit.file.current_path} className="py-3 space-y-1">
                          <div className="flex items-center justify-between gap-4">
                            <span className="text-sm font-semibold">{hit.file.current_name}</span>
                            <span className="text-xs font-mono tabular-nums text-slate-500">
                              {hit.match_mode} · score {hit.score.toFixed(2)}
                            </span>
                          </div>
                          <div className="text-xs text-slate-500 dark:text-slate-400">
                            {hit.file.file_type} · {hit.file.category}
                            {hit.file.cluster_label ? ` · Cluster: ${hit.file.cluster_label}` : ''}
                          </div>
                          {hit.file.content_preview && (
                            <div className="text-xs font-mono text-slate-600 dark:text-slate-300 bg-slate-50 dark:bg-slate-950 rounded px-2 py-1 whitespace-pre-wrap line-clamp-2">
                              {hit.file.content_preview}
                            </div>
                          )}
                          <div className="text-xs font-mono text-slate-500 dark:text-slate-400 truncate">
                            {hit.file.current_path}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}

              {activeSection === 'history' && state && (
                <div className="p-6 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 space-y-4">
                  <div>
                    <h2 className="text-base font-semibold">Operation History &amp; Safe Undo</h2>
                    <p className="text-sm text-slate-600 dark:text-slate-400">
                      Restores moved files and intact folders without overwriting existing paths.
                    </p>
                  </div>
                  {state.operations.length === 0 ? (
                    <div className="py-10 text-center text-sm text-slate-500 dark:text-slate-400 border border-dashed border-slate-200 dark:border-slate-800 rounded-lg">
                      No operations logged yet. Apply approved changes first.
                    </div>
                  ) : (
                    <div className="divide-y divide-slate-200 dark:divide-slate-800">
                      {state.operations.map((op) => (
                        <div key={op.id ?? op.timestamp} className="py-3.5 flex items-center justify-between gap-4">
                          <div className="min-w-0 space-y-1">
                            <div className="text-sm font-medium">
                              Operation #{op.id} · {op.operation_status.toUpperCase()} · Batch {op.batch_id}
                            </div>
                            <div className="text-xs font-mono text-slate-500 dark:text-slate-400 truncate">
                              Old: {op.old_path}
                            </div>
                            <div className="text-xs font-mono text-slate-600 dark:text-slate-300 truncate">
                              New: {op.new_path}
                            </div>
                          </div>
                          {op.operation_status === 'completed' && op.id !== null && (
                            <button
                              onClick={() => handleUndo(op.id!)}
                              disabled={busyAction !== null}
                              className="px-3 py-1.5 text-xs font-medium rounded-lg border border-amber-500/50 text-amber-700 dark:text-amber-300 hover:bg-amber-50 dark:hover:bg-amber-950/40 whitespace-nowrap shrink-0"
                            >
                              Undo Move
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {activeSection === 'project' && (
                <div className="space-y-6">
                  <div className="p-6 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-4">
                      <div>
                        <h2 className="text-base font-semibold">Python Automated Test Suite</h2>
                        <p className="text-sm text-slate-600 dark:text-slate-400">
                          Runs Smart_File_Organizer/tests against isolated temporary folders.
                        </p>
                      </div>
                      <button
                        onClick={handleRunPythonTests}
                        disabled={busyAction !== null}
                        className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg bg-blue-600 text-white hover:bg-blue-700 whitespace-nowrap shrink-0"
                      >
                        <Play className="w-4 h-4" />
                        <span>{busyAction === 'tests' ? 'Running Tests...' : 'Run Python Tests'}</span>
                      </button>
                    </div>
                    {testOutput && (
                      <pre className="p-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-950 text-slate-100 text-xs overflow-auto max-h-56">
                        {testOutput}
                      </pre>
                    )}
                  </div>

                  <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                    <div className="p-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                      <div className="flex items-center gap-2 text-sm font-semibold mb-3">
                        <Settings2 className="w-4 h-4" />
                        <span>Necessary Project Files ({projectFiles.length})</span>
                      </div>
                      <div className="max-h-[460px] overflow-auto space-y-1">
                        {projectFiles.map((f) => (
                          <button
                            key={f.path}
                            onClick={() => loadProjectFile(f.path)}
                            className={`w-full text-left px-2.5 py-1.5 rounded text-xs font-mono truncate transition-colors ${
                              selectedDocPath === f.path
                                ? 'bg-blue-600 text-white'
                                : 'text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                            }`}
                          >
                            {f.path}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="lg:col-span-2 p-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 flex flex-col">
                      <div className="text-xs font-mono text-slate-500 dark:text-slate-400 pb-2 mb-2 border-b border-slate-200 dark:border-slate-800">
                        Smart_File_Organizer/{selectedDocPath}
                      </div>
                      <pre className="flex-1 text-xs font-mono overflow-auto max-h-[440px] whitespace-pre-wrap text-slate-800 dark:text-slate-200">
                        {selectedFileContent}
                      </pre>
                    </div>
                  </div>
                </div>
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}
