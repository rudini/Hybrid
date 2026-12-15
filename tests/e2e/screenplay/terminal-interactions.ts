import { type Activity, type Actor, question } from './actor';
import { UseTheTerminal } from './abilities';
import type { ScreenTarget } from './target';

// The Playwright layer under the tasks for the TUI: keystrokes into the terminal and what its screen shows.
// Veilo starts at the actor's first keystroke.

export const terminalOf = (actor: Actor) => actor.abilityTo(UseTheTerminal).open();

const MARK = 'terminal mark';

// prompt_toolkit redraws the screen, so a line count is no mark: the line that shows the input sent is.
// The bottom toolbar (mode, models, folders) is redrawn at the last row and is no output.
const TOOLBAR = /(Shift\+Tab|Shift-Tab) · \/help\s*$/;
const output = (lines: string[]) => lines.filter((l) => !TOOLBAR.test(l));
function after(lines: string[], input: string | undefined) {
	const shown = output(lines);
	if (input === undefined) return shown;
	const head = `❯ ${input.split('\n')[0].slice(0, 40)}`;
	for (let i = shown.length - 1; i >= 0; i--) if (shown[i].startsWith(head)) return shown.slice(i + 1);
	return [];
}

export const KEYS = {
	enter: '\r',
	esc: '\x1b',
	ctrlC: '\x03',
	ctrlD: '\x04',
	ctrlJ: '\n',
	tab: '\t',
	shiftTab: '\x1b[Z',
	up: '\x1b[A',
	down: '\x1b[B',
	escEnter: '\x1b\r'
} as const;

export const Terminal = {
	/** Waits until the TUI shows its prompt, then marks where the next output starts */
	start: (async (actor) => {
		const terminal = await terminalOf(actor);
		const deadline = Date.now() + 30000;
		while (!(await terminal.lines()).some((l) => l.includes('❯'))) {
			if (!terminal.running) throw new Error(`Die TUI endete:\n${(await terminal.lines()).join('\n')}`);
			if (Date.now() > deadline) throw new Error(`Die TUI zeigt keine Eingabe:\n${(await terminal.lines()).join('\n')}`);
			await new Promise((resolve) => setTimeout(resolve, 50));
		}
	}) as Activity,
	/** Text typed and sent with Enter, the output after it read from here on; `\n` becomes a new line in the input */
	submit: (text: string) =>
		(async (actor) => {
			await actor.attemptsTo(Terminal.start);
			const terminal = await terminalOf(actor);
			actor.remember(MARK, text);
			// a line break in the text is typed as the TUI takes one: Esc+Enter
			const lines = text.split('\n');
			for (const [i, line] of lines.entries()) {
				await terminal.send(line);
				if (i < lines.length - 1) {
					await new Promise((resolve) => setTimeout(resolve, 60));
					await terminal.send(KEYS.escEnter);
				}
			}
			await new Promise((resolve) => setTimeout(resolve, 60));
			await terminal.send(KEYS.enter);
		}) as Activity,
	type: (text: string) =>
		(async (actor) => {
			await actor.attemptsTo(Terminal.start);
			await (await terminalOf(actor)).send(text);
		}) as Activity,
	press: (key: keyof typeof KEYS) =>
		(async (actor) => {
			await actor.attemptsTo(Terminal.start);
			await (await terminalOf(actor)).send(KEYS[key]);
		}) as Activity,
	/** Waits until the TUI is done with the last input and asks for the next one (its prompt is back below it) */
	idle: (async (actor) => {
		const terminal = await terminalOf(actor);
		const deadline = Date.now() + 30000;
		const done = async () => after(await terminal.lines(), actor.recall<string>(MARK)).some((l) => l.startsWith('❯'));
		while (!(await done())) {
			if (Date.now() > deadline) throw new Error(`Die TUI wurde nicht fertig:\n${(await terminal.lines()).join('\n')}`);
			await new Promise((resolve) => setTimeout(resolve, 50));
		}
	}) as Activity,
	/** Waits until the screen shows a text: a prompt or a question of the TUI the next keystroke answers */
	waitFor: (text: string, timeout = 15000) =>
		(async (actor) => {
			const terminal = await terminalOf(actor);
			const deadline = Date.now() + timeout;
			while (!(await terminal.lines()).join('\n').includes(text)) {
				if (Date.now() > deadline) throw new Error(`«${text}» erschien nicht:\n${(await terminal.lines()).join('\n')}`);
				await new Promise((resolve) => setTimeout(resolve, 50));
			}
		}) as Activity
};

/** Terminal questions: what the screen shows, as values; they never wait */
export const Screen = {
	/** Everything drawn since the last line sent */
	sinceLastInput: question('the screen since the last input', async (actor: Actor) =>
		after(await (await terminalOf(actor)).lines(), actor.recall<string>(MARK)).join('\n')),
	/** Everything drawn since Veilo started */
	all: question('the whole screen', async (actor: Actor) => output(await (await terminalOf(actor)).lines()).join('\n')),
	/** The bottom toolbar: mode, models, folders */
	toolbar: question('the bottom toolbar', async (actor: Actor) =>
		(await (await terminalOf(actor)).lines()).filter((l) => TOOLBAR.test(l)).at(-1)?.trim() ?? ''),
	/** The lines of a place on the screen (a panel, the footer), from the output since the last input */
	of: (target: ScreenTarget) =>
		question(`the lines of ${target}`, async (actor: Actor) =>
			target.find(after(await (await terminalOf(actor)).lines(), actor.recall<string>(MARK)))),
	exitCode: question('the exit code of the TUI', async (actor: Actor) => (await terminalOf(actor)).exitCode)
};

export const TerminalExit = {
	awaited: (async (actor) => {
		await (await terminalOf(actor)).waitForExit();
	}) as Activity
};
