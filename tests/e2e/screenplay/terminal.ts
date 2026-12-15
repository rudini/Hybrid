import { type ChildProcess, spawn } from 'node:child_process';
import { join } from 'node:path';
import xterm from '@xterm/headless';

// The TUI's protocol driver: `hybrid --tui` in a real pseudo-terminal (tests/e2e/stack/pty_bridge.py), drawn by
// xterm.js (headless) as Terminal.app or iTerm2 would draw it. Questions read the drawn screen, never the raw bytes.

const { Terminal } = xterm;
export const COLS = 120;
export const ROWS = 40;

export class TerminalSession {
	private readonly term = new Terminal({ cols: COLS, rows: ROWS, scrollback: 10000, allowProposedApi: true });
	private readonly proc: ChildProcess;
	private pending = Promise.resolve();
	exitCode: number | null = null;
	private readonly exited: Promise<number>;

	constructor(python: string, stack: string, command: string[], cwd: string) {
		this.proc = spawn(python, [join(stack, 'pty_bridge.py'), String(COLS), String(ROWS), ...command], {
			cwd,
			stdio: ['pipe', 'pipe', 'inherit']
		});
		this.proc.stdout!.on('data', (chunk: Buffer) => {
			// written in order; questions wait for the writes before they read
			this.pending = this.pending.then(() => new Promise<void>((resolve) => this.term.write(chunk, resolve)));
		});
		// the terminal's own answers (cursor position, device attributes) go back to the program, as a real one does
		this.term.onData((data) => this.proc.stdin!.writable && this.proc.stdin!.write(data));
		this.exited = new Promise((resolve) => this.proc.on('exit', (code) => resolve((this.exitCode = code ?? -1))));
	}

	get running() {
		return this.exitCode === null;
	}

	/** Keystrokes as the terminal sends them */
	async send(keys: string) {
		await this.drawn();
		this.proc.stdin!.write(keys);
	}

	async drawn() {
		await this.pending;
	}

	/** Every line drawn so far, scrollback included, without trailing spaces */
	async lines() {
		await this.drawn();
		const buffer = this.term.buffer.active;
		const out: string[] = [];
		for (let i = 0; i < buffer.length; i++) out.push(buffer.getLine(i)?.translateToString(true) ?? '');
		while (out.length && !out[out.length - 1].trim()) out.pop();
		return out;
	}

	/** The lines drawn after a mark (the line count when it was taken) */
	async linesSince(mark: number) {
		return (await this.lines()).slice(mark);
	}

	async waitForExit(timeout = 10000) {
		return Promise.race([this.exited, new Promise<number | null>((resolve) => setTimeout(() => resolve(null), timeout))]);
	}

	async close() {
		if (this.running) {
			this.proc.kill('SIGTERM');
			if ((await this.waitForExit(5000)) === null) this.proc.kill('SIGKILL');
		}
		this.term.dispose();
	}
}
