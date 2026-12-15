import { defineConfig } from '@playwright/test';
import { cucumberReporter, defineBddConfig } from 'playwright-bdd';
import type { Surface } from './tests/e2e/fixtures/veilo';

// Acceptance tests of Veilo (tests/e2e/CLAUDE.md): Gherkin scenarios of the Treuhänder, driven through the Screenplay
// layers, each scenario against its own real Veilo (tests/e2e/stack). One project per surface; a scenario runs on the
// surfaces its tags name (@web, @desktop, @tui).

const testDir = defineBddConfig({
	features: 'tests/e2e/features/**/*.feature',
	steps: ['tests/e2e/fixtures/test.ts', 'tests/e2e/steps/**/*.ts'],
	tags: 'not @wip',
	featuresRoot: 'tests/e2e/features'
});

export default defineConfig<{ surface: Surface }>({
	testDir,
	fullyParallel: true,
	workers: process.env.CI ? 2 : 4,
	timeout: 45000,
	expect: { timeout: 8000 },
	reporter: [
		...(process.env.CI ? [['list'] as const] : []),
		['html', { open: 'never', outputFolder: 'playwright-report' }],
		cucumberReporter('html', { outputFile: 'cucumber-report/report.html' })
	],
	use: {
		actionTimeout: 10000,
		screenshot: 'only-on-failure',
		trace: 'retain-on-failure'
	},
	projects: [
		{ name: 'web', grep: /@web\b/, use: { browserName: 'chromium', surface: 'web' } },
		{
			// Veilo.app shows the page in a WKWebView: WebKit, the same engine (VEILO_DESKTOP_BROWSER where it is missing)
			name: 'desktop',
			grep: /@desktop\b/,
			use: { browserName: (process.env.VEILO_DESKTOP_BROWSER as 'webkit' | 'chromium') ?? 'webkit', surface: 'desktop' }
		},
		{ name: 'tui', grep: /@tui\b/, use: { surface: 'tui' } }
	]
});
