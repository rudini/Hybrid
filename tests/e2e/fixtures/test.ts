import { test as base } from 'playwright-bdd';
import { Actor } from '../screenplay/actor';
import { BrowseTheWeb, ObserveTheStandIns, SendRequests, UseTheMacApp, UseTheTerminal } from '../screenplay/abilities';
import { installMacApp } from '../screenplay/mac-app';
import { type Surface, Veilo } from './veilo';

// The surface the scenarios run through (a Playwright project each): the browser UI, Veilo.app, or the terminal UI.
// Every scenario gets its own Veilo, set up by its Given steps before the Treuhänder's first action starts it.

export const test = base.extend<{
	surface: Surface;
	veilo: Veilo;
	treuhaender: Actor;
	fremdeWebseite: Actor;
}>({
	surface: ['web', { option: true }],

	veilo: async ({}, use, testInfo) => {
		const veilo = new Veilo(testInfo.titlePath.slice(-2).join(' '));
		await use(veilo);
		if (testInfo.status !== testInfo.expectedStatus && veilo.log()) await testInfo.attach('veilo.log', { body: veilo.log() });
		await veilo.remove();
	},

	treuhaender: async ({ surface, veilo, browser }, use, testInfo) => {
		const actor = new Actor('Treuhänder').whoCan(new ObserveTheStandIns(veilo));
		if (surface === 'tui') {
			const terminal = new UseTheTerminal(veilo);
			await use(actor.whoCan(terminal));
			// the screen as the Treuhänder saw it, for a failed scenario
			if (testInfo.status !== testInfo.expectedStatus && terminal.session)
				await testInfo.attach('terminal.txt', { body: (await terminal.session.lines()).join('\n') });
			await terminal.close();
			return;
		}
		// the page fixture would open a context first: the app needs its own, set up before the page loads
		const context = await browser.newContext({ locale: 'de-CH', viewport: { width: 1280, height: 860 } });
		if (surface === 'desktop') {
			// the app's bridges are in place before its page exists, as WKWebView has them before it loads
			const bridge = { saved: [], openedInBrowser: [] };
			await installMacApp(context, bridge);
			await use(actor.whoCan(new UseTheMacApp(await context.newPage(), veilo, bridge)));
		} else {
			await use(actor.whoCan(new BrowseTheWeb(await context.newPage(), veilo)));
		}
		await context.close();
	},

	// Any web page open in the Treuhänder's browser can send requests to 127.0.0.1; so can any program on the Mac
	fremdeWebseite: async ({ veilo }, use) => use(new Actor('fremde Webseite').whoCan(new SendRequests(veilo), new ObserveTheStandIns(veilo)))
});
