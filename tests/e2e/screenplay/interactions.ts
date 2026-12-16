import type { Locator, Page } from '@playwright/test';
import type { Activity, Actor } from './actor';
import { BrowseTheWeb } from './abilities';
import type { Target } from './target';

// The Playwright layer under the tasks for the browser UI (web and desktop): with targets/, the only place that
// drives the page. Veilo starts at the actor's first interaction.

export const pageOf = (actor: Actor): Promise<Page> => actor.abilityTo(BrowseTheWeb).open();
const on = (target: Target, act: (element: Locator) => Promise<unknown>): Activity => async (actor) =>
	act(target.locate(await pageOf(actor)));

export const Open = {
	veilo: (async (actor) => {
		await pageOf(actor);
	}) as Activity,
	reload: (async (actor) => {
		const page = await pageOf(actor);
		await page.reload();
		await page.locator('#q').waitFor();
	}) as Activity,
	/** A second window on the same Veilo (another tab, or the app and a browser) */
	inNewWindow: (async (actor) => {
		const page = await pageOf(actor);
		const other = await page.context().newPage();
		await other.goto(actor.abilityTo(BrowseTheWeb).url);
		await other.locator('#q').waitFor();
		actor.remember('second window', other);
		actor.abilityTo(BrowseTheWeb).switchTo(other);
	}) as Activity,
	/** Back to the first window */
	firstWindow: (async (actor) => {
		actor.abilityTo(BrowseTheWeb).switchTo(null);
	}) as Activity
};

export const Click = {
	on: (target: Target) => on(target, (element) => element.click()),
	/** A control that may only be reached by keyboard or covered by an overlay: clicked by its own handler */
	programmatically: (target: Target) => on(target, (element) => element.dispatchEvent('click'))
};

export const Enter = {
	theValue: (value: string) => ({
		into: (target: Target) => on(target, (element) => element.fill(value))
	})
};

/** Typed key by key, as a person types (Enter.theValue fills the field at once) */
export const Type = {
	text: (text: string) => ({
		into: (target: Target) => on(target, (element) => element.pressSequentially(text))
	})
};

export const Press = {
	key: (key: string) => (async (actor) => (await pageOf(actor)).keyboard.press(key)) as Activity,
	keyIn: (key: string, target: Target) => on(target, (element) => element.press(key))
};

export const Select = {
	option: (value: string) => ({
		from: (target: Target) => on(target, (element) => element.selectOption(value))
	}),
	/** A passage of the text as a person selects it with the mouse, also across highlighted parts */
	text: (text: string) => ({
		in: (target: Target) =>
			on(target, (element) =>
				element.evaluate((root, wanted) => {
					const nodes: Text[] = [];
					const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
					for (let n = walker.nextNode(); n; n = walker.nextNode()) nodes.push(n as Text);
					const all = nodes.map((n) => n.data).join('');
					const start = all.indexOf(wanted);
					if (start < 0) throw new Error(`«${wanted}» steht nicht im Text: ${all}`);
					const at = (offset: number, end: boolean): [Text, number] => {
						let seen = 0;
						for (const n of nodes) {
							if (offset < seen + n.data.length || (end && offset === seen + n.data.length)) return [n, offset - seen];
							seen += n.data.length;
						}
						return [nodes[nodes.length - 1], nodes[nodes.length - 1].data.length];
					};
					const range = document.createRange();
					range.setStart(...at(start, false));
					range.setEnd(...at(start + wanted.length, true));
					getSelection()?.removeAllRanges();
					getSelection()?.addRange(range);
					root.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
				}, text)
			)
	})
};

export const Check = {
	on: (target: Target) => on(target, (element) => element.check()),
	off: (target: Target) => on(target, (element) => element.uncheck())
};

export const Upload = {
	files: (paths: string[]) => ({
		with: (target: Target) => on(target, (element) => element.setInputFiles(paths))
	})
};

/** Files dragged from the Finder onto the page */
export const Drop = {
	files: (files: { name: string; content: string }[]) =>
		(async (actor) => {
			const page = await pageOf(actor);
			const data = await page.evaluateHandle((all) => {
				const dt = new DataTransfer();
				for (const f of all) dt.items.add(new File([f.content], f.name, { type: 'text/plain' }));
				return dt;
			}, files);
			await page.dispatchEvent('body', 'dragover', { dataTransfer: data });
			await page.dispatchEvent('body', 'drop', { dataTransfer: data });
		}) as Activity
};

/** A click that makes the browser download a file; the file is kept for questions about it */
export const Download = {
	by: (target: Target) =>
		(async (actor) => {
			const page = await pageOf(actor);
			const [download] = await Promise.all([page.waitForEvent('download'), target.locate(page).click()]);
			const path = await download.path();
			const { readFile } = await import('node:fs/promises');
			actor.remember('downloads', [
				...(actor.recall<{ filename: string; text: string }[]>('downloads') ?? []),
				{ filename: download.suggestedFilename(), text: await readFile(path, 'utf8') }
			]);
		}) as Activity
};

/** The answer to the next browser dialog (`confirm`): the page asks before it deletes */
export const Dialogs = {
	accept: (async (actor) => {
		(await pageOf(actor)).once('dialog', (dialog) => dialog.accept());
	}) as Activity,
	dismiss: (async (actor) => {
		(await pageOf(actor)).once('dialog', (dialog) => dialog.dismiss());
	}) as Activity
};

export const Window = {
	width: (width: number) => (async (actor) => (await pageOf(actor)).setViewportSize({ width, height: 860 })) as Activity
};

/** The clipboard as the page wrote it (Copy) */
export const Clipboard = {
	allowWriting: (async (actor) => {
		const page = await pageOf(actor);
		// one script for all engines: a copy the page makes lands here; Firefox and WebKit refuse the permission API
		await page.evaluate(() => {
			const w = window as unknown as { __copied: string[] };
			w.__copied = [];
			Object.defineProperty(navigator, 'clipboard', {
				configurable: true,
				value: { writeText: async (text: string) => void w.__copied.push(text) }
			});
		});
	}) as Activity
};
