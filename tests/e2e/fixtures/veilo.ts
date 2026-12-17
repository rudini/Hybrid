import { type ChildProcess, execFileSync, spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, utimesSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

// One Veilo per scenario: the real `veilo --ui` / `veilo --tui` (tests/e2e/stack/veilo_e2e.py) in its own folder,
// with its own HOME (config, ~/.veilo, the Treuhänder's folders). Only the Privacy Gate's model, the local model and
// the cloud CLIs are stand-ins; what they do is written here before or while the scenario runs.

const HERE = dirname(fileURLToPath(import.meta.url));
export const REPO = resolve(HERE, '../../..');
const STACK = join(REPO, 'tests/e2e/stack');

/** PDF, Word, Excel, pictures and ZIP archives are made from their text by stack/make_document.py */
const DOCUMENT = /\.(pdf|docx|xlsx|png|zip)$/i;
const makeDocument = (path: string, text: string) => {
	execFileSync(PYTHON, [join(STACK, 'make_document.py'), path, text], { stdio: ['ignore', 'ignore', 'inherit'] });
};

/** The Python that runs Veilo: VEILO_PYTHON, else a venv in the checkout, else python3 */
export const PYTHON =
	process.env.VEILO_PYTHON ??
	[join(REPO, '.venv-e2e/bin/python'), join(REPO, '.venv/bin/python')].find((p) => existsSync(p)) ??
	'python3';

export type Surface = 'web' | 'desktop' | 'tui';

/** A step of the cloud stand-in (tests/e2e/stack/fake_cloud.py) */
export type CloudStep =
	| { say: string }
	| { tool: 'list_files' | 'read_file' | 'ask_local'; args?: Record<string, unknown> }
	| { web_search: string; urls?: string[] }
	| { web_fetch: string }
	| { sleep: number }
	| { fail: string };

/** What reached the cloud stand-in: the prompt, a tool result, a search, or a tool Veilo refused it */
export type Seen = { kind: 'prompt' | 'tool_result' | 'web_search' | 'web_fetch' | 'blocked'; text: string; tool?: string; cli?: string; model?: string; resume?: boolean };

export class Veilo {
	readonly dir: string;
	readonly home: string;
	private readonly e2e: string;
	private readonly config: Record<string, unknown> = { language: 'de' };
	private readonly cloud: { logged_in?: boolean; login?: string; plans: { when: string; steps: CloudStep[] }[]; missing_clis?: string[] } = { plans: [] };
	private readonly gate: { persons: string[]; addresses: string[]; fail?: boolean } = { persons: [], addresses: [] };
	/** Folders connected when Veilo starts (`--dir`) */
	readonly connected: string[] = [];
	process: ChildProcess | null = null;
	/** The backend's own process; on the desktop its parent is the app (a shell standing in for Veilo.app) */
	backendPid = 0;
	url = '';
	private stderr = '';
	/** The folder each file was put in, to name it as the cloud does */
	private readonly paths = new Map<string, string>();

	constructor(name: string) {
		this.dir = join(tmpdir(), 'veilo-e2e', `${name.replace(/[^\w-]+/g, '-').slice(0, 60)}-${process.pid}-${Date.now().toString(36)}`);
		this.home = join(this.dir, 'home');
		this.e2e = join(this.dir, '.e2e');
		mkdirSync(this.home, { recursive: true });
		mkdirSync(this.e2e, { recursive: true });
		this.flush();
	}

	get running() {
		if (!this.backendPid) return false;
		try {
			process.kill(this.backendPid, 0);
			return true;
		} catch {
			return false;
		}
	}

	private write(name: string, data: unknown) {
		writeFileSync(join(this.e2e, name), JSON.stringify(data));
	}

	private flush() {
		this.write('setup.json', { config: this.config });
		this.write('cloud.json', this.cloud);
		this.write('gate.json', this.gate);
	}

	/** A setting in config.toml; only before Veilo starts, as the person would have set it earlier */
	setting(key: string, value: unknown) {
		if (this.running) throw new Error(`Veilo läuft schon: «${key}» muss vor dem Start gesetzt sein`);
		this.config[key] = value;
		this.flush();
	}

	settingOf(key: string) {
		return this.config[key];
	}

	/** A folder in the Treuhänder's home (e.g. `Documents/Mandant Huber`), created with its files */
	folder(path: string, files: Record<string, string | Buffer> = {}) {
		const full = join(this.home, path);
		mkdirSync(full, { recursive: true });
		for (const [name, content] of Object.entries(files)) {
			mkdirSync(dirname(join(full, name)), { recursive: true });
			if (typeof content === 'string' && DOCUMENT.test(name)) makeDocument(join(full, name), content);
			else writeFileSync(join(full, name), content);
			this.paths.set(name, full);
		}
		return full;
	}

	connectAtStart(path: string) {
		this.connected.push(join(this.home, path));
	}

	/** Where a file outside Veilo's folders lies */
	outside(name: string) {
		return join(this.dir, 'outside', name);
	}

	/** A file outside Veilo's folders (to attach or drop) */
	file(name: string, content: string | Buffer) {
		const full = this.outside(name);
		mkdirSync(dirname(full), { recursive: true });
		writeFileSync(full, content);
		return full;
	}

	/** What the cloud does for a prompt containing `when`; a second call for the same `when` adds to its steps */
	cloudAnswers(when: string, steps: CloudStep[]) {
		const plan = this.cloud.plans.find((p) => p.when === when);
		if (plan) plan.steps.push(...steps);
		else this.cloud.plans.unshift({ when, steps });
		this.flush();
	}

	/** How the cloud names a file of a connected folder */
	pathOf(file: string) {
		// relative to the first connected folder; the others by their alias (veilo/app.py, _root_aliases)
		const folder = this.paths.get(file);
		if (!folder || folder === this.connected[0]) return file;
		return `@${basename(folder)}/${file}`;
	}

	cloudLoggedIn(on: boolean) {
		this.cloud.logged_in = on;
		this.flush();
	}

	cloudLogin(outcome: 'ok' | 'fail' | 'wait') {
		this.cloud.login = outcome;
		this.flush();
	}

	finishLogin() {
		writeFileSync(join(this.e2e, 'login-done'), '');
	}

	cloudNotInstalled(cli: string) {
		this.cloud.missing_clis = [...(this.cloud.missing_clis ?? []), cli];
		this.flush();
	}

	gateFinds(kind: 'persons' | 'addresses', value: string) {
		this.gate[kind].push(value);
		this.flush();
	}

	gateFails() {
		this.gate.fail = true;
		this.flush();
	}

	localModel(behaviour: { reply?: string; status?: number; models?: string[]; no_tools?: boolean }) {
		this.write('local.json', behaviour);
	}

	/** What the macOS folder dialog answers: a folder, or null when the person cancels it */
	picker(path: string | null) {
		const file = join(this.e2e, 'picker.txt');
		if (path === null) rmSync(file, { force: true });
		else writeFileSync(file, path);
	}

	/** Everything the cloud stand-in received, oldest first */
	seen(): Seen[] {
		const file = join(this.e2e, 'cloud-seen.jsonl');
		if (!existsSync(file)) return [];
		return readFileSync(file, 'utf8').split('\n').filter(Boolean).map((line) => JSON.parse(line));
	}

	/** The messages each request to the local model carried */
	localSeen(): string[] {
		const file = join(this.e2e, 'local-seen.jsonl');
		return existsSync(file) ? readFileSync(file, 'utf8').split('\n').filter(Boolean) : [];
	}

	/** The files under ~/.veilo whose name starts with prefix (uploads-…, audit.jsonl, conversations …) */
	/** A conversation Veilo saved some days ago (~/.veilo/conversations, as veilo/history.py writes it) */
	savedConversation(title: string, daysAgo: number) {
		const dir = join(this.home, '.veilo/conversations');
		mkdirSync(dir, { recursive: true, mode: 0o700 });
		const when = new Date(Date.now() - daysAgo * 86_400_000);
		const ts = when.toISOString().slice(0, 19);
		const id = `e2e-${title.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`.slice(0, 64);
		const file = join(dir, `${id}.json`);
		const turn = { ts, question: title, answer: 'Gespeicherte Antwort.', local_only: false, cloud: 'claude', model: '' };
		writeFileSync(file, JSON.stringify({ id, title, created_at: ts, updated_at: ts, local_only: false, turns: [turn], known: [] }), { mode: 0o600 });
		utimesSync(file, when, when);
	}

	/** config.toml as Veilo left it: what the Treuhänder saved survives the next start */
	savedConfig() {
		const path = join(this.home, '.config/veilo/config.toml');
		return existsSync(path) ? readFileSync(path, 'utf-8') : '';
	}

	veiloFiles(prefix: string) {
		const dir = join(this.home, '.veilo');
		return existsSync(dir) ? readdirSync(dir).filter((name) => name.startsWith(prefix)) : [];
	}

	/** The arguments `veilo` gets: a surface's own, then the folders connected at start */
	private args(surface: Surface) {
		const dirs = this.connected.flatMap((d) => ['--dir', d]);
		if (surface === 'tui') return ['--tui', '--no-cwd', ...dirs];
		// the macOS app (VeiloApp.swift, startBackend): no folder until the person picks one, ends with the app
		if (surface === 'desktop') return ['--ui', '--no-open', '--no-cwd', '--exit-with-parent', ...dirs];
		return ['--ui', '--no-open', '--no-cwd', ...dirs];
	}

	/** The command line that starts Veilo for a surface (the TUI runs it inside a terminal) */
	command(surface: Surface) {
		return [PYTHON, join(STACK, 'veilo_e2e.py'), this.dir, ...this.args(surface)];
	}

	/** Starts the browser UI and answers its address, as `veilo UI: <url>` announces it */
	async startUi(surface: Exclude<Surface, 'tui'>) {
		this.flush();
		const [cmd, ...args] = this.command(surface);
		// the macOS app starts it in ~/Documents when that exists
		const cwd = surface === 'desktop' && existsSync(join(this.home, 'Documents')) ? join(this.home, 'Documents') : this.dir;
		this.stderr = '';
		// the desktop backend's parent is the app: a shell that only waits, so a force quit can end it alone
		const proc =
			surface === 'desktop'
				? spawn('sh', ['-c', '"$@" & echo $!; wait $!', 'veilo-app', cmd, ...args], { cwd, stdio: ['ignore', 'pipe', 'pipe'], env: { ...process.env, PYTHONUNBUFFERED: '1' } })
				: spawn(cmd, args, { cwd, stdio: ['ignore', 'ignore', 'pipe'], env: { ...process.env, PYTHONUNBUFFERED: '1' } });
		this.process = proc;
		this.backendPid = proc.pid ?? 0;
		proc.stdout?.once('data', (chunk: Buffer) => (this.backendPid = Number(chunk.toString().trim()) || this.backendPid));
		this.url = await new Promise<string>((resolve, reject) => {
			const timer = setTimeout(() => reject(new Error(`Veilo startete nicht:\n${this.stderr}`)), 30000);
			proc.stderr!.on('data', (chunk: Buffer) => {
				this.stderr += chunk.toString();
				const m = this.stderr.match(/veilo UI: (http:\/\/127\.0\.0\.1:\d+\/\?t=\S+)/);
				if (m) {
					clearTimeout(timer);
					resolve(m[1]);
				}
			});
			proc.on('exit', (code) => {
				clearTimeout(timer);
				reject(new Error(`Veilo endete mit Code ${code}:\n${this.stderr}`));
			});
		});
		return this.url;
	}

	/** What Veilo logged on stderr (status lines) */
	log() {
		return this.stderr;
	}

	/** Waits until the backend has ended; false when it still runs after the timeout */
	async ended(timeout = 8000) {
		const deadline = Date.now() + timeout;
		while (this.running && Date.now() < deadline) await new Promise((resolve) => setTimeout(resolve, 100));
		return !this.running;
	}

	/** Ends Veilo as the macOS app does when it quits: SIGTERM, then the cleanup runs */
	async stop(signal: NodeJS.Signals = 'SIGTERM') {
		if (!this.running) return;
		process.kill(this.backendPid, signal);
		if (!(await this.ended(5000))) process.kill(this.backendPid, 'SIGKILL');
		this.process?.kill('SIGKILL');
	}

	/** The app (the backend's parent) is killed: no signal reaches the backend */
	async killParent() {
		this.process?.kill('SIGKILL');
		return this.ended(8000);
	}

	async remove() {
		await this.stop();
		if (!process.env.VEILO_E2E_KEEP) rmSync(this.dir, { recursive: true, force: true });
	}
}
