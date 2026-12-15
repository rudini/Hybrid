import type { Locator } from '@playwright/test';
import { type Actor, type Question, question } from './actor';
import { pageOf } from './interactions';
import type { Target } from './target';

// Web questions: what the page shows, as values. They never wait for the page (`actor.sees` asks again until the
// expectation holds); a target that is not there answers null, false or 0.

const about = <T>(target: Target, description: string, answer: (element: Locator) => Promise<T>) =>
	question(`${description} ${target}`, async (actor) => answer(target.locate(await pageOf(actor))));

// Whitespace as Playwright's toHaveText normalizes it
const normalized = (text: string) => text.replace(/​/g, '').trim().replace(/\s+/g, ' ');
const quick = { timeout: 1000 };

async function single<T>(element: Locator, answer: (element: Locator) => Promise<T>): Promise<T | null> {
	const count = await element.count();
	if (count > 1) throw new Error(`strict mode: ${count} elements found`);
	return count ? answer(element) : null;
}

const textsOf = async (element: Locator) =>
	(await element.evaluateAll((all) => all.map((one) => (one as HTMLElement).innerText ?? one.textContent ?? ''))).map(normalized);

export const Text = {
	of: (target: Target) => about(target, 'the text of', (element) => single(element, async (one) => (await textsOf(one))[0])),
	ofAll: (target: Target) => about(target, 'the texts of', textsOf)
};

export const Value = {
	of: (target: Target) => about(target, 'the value of', (element) => single(element, (one) => one.inputValue(quick)))
};

export const Attribute = {
	named: (name: string) => ({
		of: (target: Target) =>
			about(target, `the attribute ${name} of`, (element) => single(element, (one) => one.getAttribute(name, quick)))
	})
};

export const Visibility = {
	of: (target: Target) =>
		about(target, 'whether one shows:', async (element) => {
			for (const one of await element.all()) if (await one.isVisible()) return true;
			return false;
		})
};

export const Count = {
	of: (target: Target) => about(target, 'the number of', (element) => element.count())
};

export const Enabled = {
	of: (target: Target) =>
		about(target, 'whether it can be used:', (element) => single(element, (one) => one.isEnabled(quick)))
};

export const Checked = {
	of: (target: Target) => about(target, 'whether it is on:', (element) => single(element, (one) => one.isChecked(quick)))
};

/** Whether the element has the keyboard focus */
export const Focus = {
	on: (target: Target) =>
		about(target, 'whether it has the focus:', (element) =>
			single(element, (one) => one.evaluate((el) => el === document.activeElement || el.contains(document.activeElement))))
};

/** The page's own state as a value: what the document says (a class on <html>, the page's language) */
export const Document = {
	hasClass: (name: string) =>
		question(`whether the document has the class ${name}`, async (actor: Actor) =>
			(await pageOf(actor)).evaluate((n) => document.documentElement.classList.contains(n), name)),
	language: question('the language of the page', async (actor: Actor) =>
		(await pageOf(actor)).evaluate(() => document.documentElement.lang)),
	scrollsSideways: question('whether the page scrolls sideways', async (actor: Actor) =>
		(await pageOf(actor)).evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1)),
	/** Everything the page holds, the values of its fields included: what a script on it could read */
	everything: question('everything on the page', async (actor: Actor) =>
		(await pageOf(actor)).evaluate(() =>
			document.documentElement.outerHTML + [...document.querySelectorAll('input, textarea')].map((e) => (e as HTMLInputElement).value).join('\n'))),
	copied: question('what the page copied', async (actor: Actor) =>
		(await pageOf(actor)).evaluate(() => (window as unknown as { __copied?: string[] }).__copied ?? []))
};

/** The text of each element as the document holds it, also where it is folded away (closed <details>) */
export const Content = {
	ofAll: (target: Target) =>
		about(target, 'the content of', async (element) => element.evaluateAll((all) => all.map((one) => one.textContent ?? '')))
};

/** The rows of a table: the text of each cell */
export const Rows = {
	of: (target: Target) =>
		about(target, 'the rows of', async (element) =>
			(await element.evaluateAll((rows) => rows.map((r) => [...r.querySelectorAll('th, td')].map((c) => c.textContent ?? '')))).map(
				(row) => row.map(normalized)
			))
};

/** The files the browser downloaded (Download.by) */
export const Downloads = {
	names: question('the files downloaded', (actor: Actor) => (actor.recall<{ filename: string }[]>('downloads') ?? []).map((d) => d.filename)),
	texts: question('the texts downloaded', (actor: Actor) => (actor.recall<{ text: string }[]>('downloads') ?? []).map((d) => d.text))
};
