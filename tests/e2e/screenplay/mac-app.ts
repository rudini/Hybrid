import type { BrowserContext } from '@playwright/test';
import { type Activity, type Actor, question } from './actor';
import { type MacAppBridge, UseTheMacApp } from './abilities';
import { pageOf } from './interactions';

// What Veilo.app (macos/HybridApp.swift) does to the page and the backend, done the same way: the same JavaScript
// for its menu items, the same request for a folder dropped on the Dock icon, the same signal when it quits.

const app = (actor: Actor) => actor.abilityTo(UseTheMacApp);

/** Before the page loads: what the app's WKWebView sets up (setupWindow) */
export async function installMacApp(context: BrowserContext, ability: MacAppBridge) {
	await context.exposeBinding('__veiloSave', (_source, message: { filename: string; text: string }) => {
		ability.saved.push(message);
	});
	await context.exposeBinding('__veiloOpenExternal', (_source, url: string) => {
		ability.openedInBrowser.push(url);
	});
	await context.addInitScript(() => {
		const w = window as unknown as Record<string, unknown>;
		// WKScriptMessageHandlers: hybridSave (SaveHandler) and hybridRetry (RetryHandler)
		w.webkit = {
			messageHandlers: {
				hybridSave: { postMessage: (m: unknown) => (w.__veiloSave as (m: unknown) => void)(m) },
				hybridRetry: { postMessage: () => location.reload() }
			}
		};
		// createWebViewWith / decidePolicyFor: links outside Veilo open in the default browser, never in the window
		document.addEventListener(
			'click',
			(e) => {
				const a = (e.target as Element | null)?.closest?.('a[href]') as HTMLAnchorElement | null;
				if (!a || (a.host === location.host && a.protocol === location.protocol)) return;
				if (/^https?:$/.test(a.protocol)) {
					e.preventDefault();
					(w.__veiloOpenExternal as (u: string) => void)(a.href);
				}
			},
			true
		);
		// WKUserScript at document start: the page leaves room for the traffic lights. WebKit has <html> by then;
		// Chromium may not yet, so the class goes on as soon as it is there
		const mark = () => document.documentElement.classList.add('macapp');
		if (document.documentElement) mark();
		else
			new MutationObserver((_, observer) => {
				if (!document.documentElement) return;
				mark();
				observer.disconnect();
			}).observe(document, { childList: true });
	});
}

export const MacApp = {
	/** Menu «Veilo › Einstellungen …» (⌘,): openSettings() */
	openSettingsFromMenu: (async (actor) => {
		const opened = await (await pageOf(actor)).evaluate(
			"(() => { const b = document.querySelector('[data-settings]:not(:disabled)'); b?.click(); return !!b; })()"
		);
		actor.remember('menu beeped', opened !== true);
	}) as Activity,
	/** Menu «Neu laden» (⌘R): reloadPage() loads the backend's address again */
	reloadFromMenu: (async (actor) => {
		const page = await pageOf(actor);
		await page.goto(app(actor).url);
		await page.locator('#q').waitFor();
	}) as Activity,
	/** Folders dropped on the Dock icon: connectFoldersAtRuntime() */
	dropFoldersOnDockIcon: (paths: string[]) =>
		(async (actor) => {
			const page = await pageOf(actor);
			const failures: string[] = [];
			for (const path of paths) {
				const res = await page.request.post(new URL('/folders', app(actor).url).href + new URL(app(actor).url).search, {
					data: { path, connect: true }
				});
				if (!res.ok()) failures.push(`${path.split('/').pop()}: ${(await res.json().catch(() => ({}))).error ?? ''}`);
			}
			await page.evaluate("if (typeof loadFolders === 'function') loadFolders(); if (typeof loadInfo === 'function') loadInfo();");
			actor.remember('dock alert', failures.join('\n'));
		}) as Activity,
	/** «Veilo beenden» (⌘Q): applicationWillTerminate stops the backend with SIGTERM */
	quit: (async (actor) => {
		await app(actor).veilo.stop('SIGTERM');
	}) as Activity,
	/** The app crashes or is force-quit: no signal reaches the backend, it notices its parent is gone */
	forceQuit: (async (actor) => {
		await app(actor).veilo.killParent();
	}) as Activity
};

export const MacAppState = {
	menuBeeped: question('whether the menu item only beeped', (actor: Actor) => actor.recall<boolean>('menu beeped')),
	dockAlert: question('the alert after dropping folders', (actor: Actor) => actor.recall<string>('dock alert') ?? ''),
	savedFiles: question('the files the app saved', (actor: Actor) => app(actor).saved.map((s) => s.filename)),
	savedTexts: question('the texts the app saved', (actor: Actor) => app(actor).saved.map((s) => s.text)),
	openedInBrowser: question('the links opened in the default browser', (actor: Actor) => app(actor).openedInBrowser),
	backendRunning: question('whether the backend still runs', (actor: Actor) => app(actor).veilo.running)
};
