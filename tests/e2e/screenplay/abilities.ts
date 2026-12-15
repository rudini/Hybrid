import type { Page } from '@playwright/test';
import { join } from 'node:path';
import { PYTHON, REPO, type Surface, type Veilo } from '../fixtures/veilo';
import type { Activity, Actor, Question } from './actor';
import { TerminalSession } from './terminal';

// Abilities: how an actor reaches Veilo. A task or question for several surfaces picks its implementation with
// `throughSurface`; the actor's ability decides which one runs.

/** The browser UI (`hybrid --ui`) in a browser: Chromium, Firefox or Safari's engine */
export class BrowseTheWeb {
	/** What the browser logged and threw since the page loaded, shown when an interaction fails */
	readonly console: string[] = [];
	private opened = false;
	/** The window the actor works in: the first one, unless it switched to another */
	private current: Page | null = null;

	constructor(
		public readonly page: Page,
		public readonly veilo: Veilo,
		public readonly surface: Exclude<Surface, 'tui'> = 'web'
	) {
		page.on('console', (m) => m.type() === 'error' && this.console.push(`${m.type()}: ${m.text()}`));
		page.on('pageerror', (e) => this.console.push(e.stack ?? e.message));
	}

	/** Veilo starts at the first thing the actor does: what the scenario set up before is in place by then */
	async open() {
		if (this.opened) return this.current ?? this.page;
		this.opened = true;
		const url = await this.veilo.startUi(this.surface);
		await this.page.goto(url);
		await this.page.locator('#q').waitFor();
		return this.page;
	}

	/** Work goes on in another window of the same browser (null: back to the first) */
	switchTo(page: Page | null) {
		this.current = page;
	}

	/** The address with the session token, for a second window */
	get url() {
		return this.veilo.url;
	}
}

/**
 * Veilo.app (macos/HybridApp.swift): the same page in WebKit, the engine of its WKWebView, started and driven the way
 * the app does it. The app's own Swift parts (loading and error screens, menus as native objects) are not drawn here;
 * what they do to the page and the backend is (`screenplay/mac-app.ts`).
 */
/** What the app's bridges received from the page (screenplay/mac-app.ts installs them) */
export type MacAppBridge = {
	/** Texts the page handed to the app to save (the `hybridSave` bridge) */
	saved: { filename: string; text: string }[];
	/** Links the app opened in the default browser instead of its window */
	openedInBrowser: string[];
};

export class UseTheMacApp extends BrowseTheWeb {
	constructor(
		page: Page,
		veilo: Veilo,
		readonly bridge: MacAppBridge
	) {
		super(page, veilo, 'desktop');
	}

	get saved() {
		return this.bridge.saved;
	}

	get openedInBrowser() {
		return this.bridge.openedInBrowser;
	}
}

/** `hybrid --tui` in a terminal */
export class UseTheTerminal {
	session: TerminalSession | null = null;

	constructor(public readonly veilo: Veilo) {}

	async open() {
		if (this.session) return this.session;
		this.session = new TerminalSession(PYTHON, join(REPO, 'tests/e2e/stack'), this.veilo.command('tui'), this.veilo.dir);
		return this.session;
	}

	async close() {
		await this.session?.close();
	}
}

/** What the stand-ins around Veilo saw: the cloud's prompts and tool results, the local model's requests, the files */
export class ObserveTheStandIns {
	constructor(public readonly veilo: Veilo) {}
}

/** Plain HTTP to Veilo's loopback server, as any web page or program on the Mac can send it */
export class SendRequests {
	constructor(public readonly veilo: Veilo) {}

	async to(path: string, init: { method?: string; token?: string | null; host?: string; body?: unknown } = {}) {
		const base = new URL(this.veilo.url);
		const token = init.token === undefined ? base.searchParams.get('t') : init.token;
		const url = `${base.origin}${path}${token === null ? '' : `?t=${encodeURIComponent(token)}`}`;
		// fetch may not set Host: the request goes out through node's http module for that
		const { request } = await import('node:http');
		return new Promise<number>((resolve, reject) => {
			const body = init.body === undefined ? undefined : JSON.stringify(init.body);
			const req = request(url, {
				method: init.method ?? 'GET',
				headers: { ...(init.host ? { Host: init.host } : {}), ...(body ? { 'Content-Type': 'application/json' } : {}) }
			}, (res) => {
				res.resume();
				resolve(res.statusCode ?? 0);
			});
			req.on('error', reject);
			req.end(body);
		});
	}
}

/** One activity or question with an implementation per surface; the desktop uses the web one unless it has its own */
export function throughSurface<T extends Activity | Question<unknown>>(ways: { web: T; tui: T; desktop?: T }): T {
	const pick = (actor: Actor) =>
		actor.can(UseTheTerminal) ? ways.tui : actor.can(UseTheMacApp) ? (ways.desktop ?? ways.web) : ways.web;
	if (typeof ways.web === 'function') return ((actor: Actor) => (pick(actor) as Activity)(actor)) as T;
	return {
		answeredBy: (actor: Actor) => actor.answer(pick(actor) as Question<unknown>),
		toString: () => String(ways.web)
	} as T;
}
