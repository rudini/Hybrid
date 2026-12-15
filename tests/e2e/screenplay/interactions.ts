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

export const Press = {
	key: (key: string) => (async (actor) => (await pageOf(actor)).keyboard.press(key)) as Activity,
	keyIn: (key: string, target: Target) => on(target, (element) => element.press(key))
};

export const Select = {
	option: (value: string) => ({
		from: (target: Target) => on(target, (element) => element.selectOption(value))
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
