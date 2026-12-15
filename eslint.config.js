import tseslint from 'typescript-eslint';

// Screenplay layers of the acceptance tests (tests/e2e/CLAUDE.md): Playwright, the terminal and the stand-ins' files
// are driven only in screenplay/, targets/ and fixtures/. Steps say what the Treuhänder does and sees, tasks combine
// interactions, questions read without waiting.

const E2E = 'tests/e2e';
const outside = 'Playwright is driven only in tests/e2e/screenplay/ and tests/e2e/targets/ (tests/e2e/CLAUDE.md)';
// methods of Playwright's page, locator, keyboard …; a call on a screenplay namespace (Click.on, Terminal.press) is fine
const playwright =
	'click|dblclick|tap|fill|clear|type|press|pressSequentially|selectOption|check|uncheck|setChecked|setInputFiles|hover|focus|blur|dragTo|dispatchEvent|goto|reload|route|waitFor|waitForEvent|waitForURL|waitForTimeout|waitForSelector|waitForFunction|evaluate|evaluateAll|evaluateHandle|setViewportSize|addInitScript|exposeBinding|screenshot|getByRole|getByText|getByTestId|getByLabel|locator|textContent|innerText|inputValue|getAttribute|isVisible|isChecked|isEnabled|newPage|newContext';
const noPlaywright = [
	{
		selector: `CallExpression[callee.property.name=/^(${playwright})$/]:not([callee.object.name=/^[A-Z]/])`,
		message: `${outside}: use an Interaction (screenplay/interactions.ts, terminal-interactions.ts) or a Target with a question`
	},
	{
		selector: 'ObjectPattern > Property[key.name=/^(page|context|browser|request)$/]',
		message: `${outside}: reach Veilo through an actor, not through the page or Playwright fixtures`
	},
	{ selector: "ImportExpression, CallExpression[callee.name='require']", message: `${outside}: static imports only` }
];
const noWaiting = [
	{
		selector: "CallExpression[callee.name=/^(setTimeout|setInterval)$/], CallExpression[callee.property.name=/^(sees|attemptsTo)$/]",
		message: 'A question answers what is there now and never waits or acts: actor.sees asks it again (tests/e2e/CLAUDE.md)'
	}
];
const noExpect = [
	{
		selector: "CallExpression[callee.name='expect']",
		message: 'Assert with actor.sees(question); expect only for matchers like expect.stringContaining (tests/e2e/CLAUDE.md)'
	}
];
const imports = (patterns) => ['error', { patterns }];
const playwrightImport = { group: ['@playwright/test', 'playwright', '@xterm/*'], message: outside };
const pageAbilities = { group: ['**/screenplay/abilities'], importNames: ['BrowseTheWeb', 'UseTheMacApp', 'UseTheTerminal'], message: `${outside}: the page and the terminal stay in the abilities` };
const lowerLayers = (what) => ({
	group: ['**/targets/**', '**/screenplay/interactions', '**/screenplay/terminal-interactions', '**/screenplay/mac-app', '**/screenplay/requests'],
	message: `${what} name what the Treuhänder does and sees: they use tasks/ and questions/, which use the screenplay layer (tests/e2e/CLAUDE.md)`
});

export default tseslint.config(
	{ ignores: ['node_modules/', '.features-gen/', 'playwright-report/', 'test-results/', 'cucumber-report/', '.venv*/', 'site/', 'eval/'] },
	{ files: [`${E2E}/**/*.ts`, 'playwright.config.ts', 'eslint.config.js'], extends: [tseslint.configs.recommended] },
	{
		files: [`${E2E}/**/*.ts`],
		rules: { '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_', varsIgnorePattern: '^_' }] }
	},
	{
		files: [`${E2E}/steps/**/*.ts`],
		rules: {
			'no-restricted-syntax': ['error', ...noPlaywright, ...noExpect],
			// steps may take `expect` for matchers (expect.stringContaining), nothing else of Playwright
			'no-restricted-imports': imports([
				{ ...playwrightImport, group: ['playwright', '@xterm/*'] },
				{ group: ['@playwright/test'], importNames: ['test', 'Page', 'Locator', 'BrowserContext'], message: outside },
				pageAbilities,
				lowerLayers('Steps')
			])
		}
	},
	{
		files: [`${E2E}/tasks/**/*.ts`],
		rules: {
			'no-restricted-syntax': ['error', ...noPlaywright, ...noExpect],
			'no-restricted-imports': imports([playwrightImport, pageAbilities])
		}
	},
	{
		files: [`${E2E}/questions/**/*.ts`],
		rules: {
			'no-restricted-syntax': ['error', ...noPlaywright, ...noExpect, ...noWaiting],
			'no-restricted-imports': imports([
				playwrightImport,
				pageAbilities,
				{ group: ['**/screenplay/interactions', '**/tasks/**'], message: 'A question reads; it does not act (tests/e2e/CLAUDE.md)' }
			])
		}
	}
);
