import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';
import { Screen, Terminal, TerminalExit } from '../screenplay/terminal-interactions';

const { When, Then } = createBdd(test);

When('der Treuhänder in der leeren Eingabe Ctrl+D drückt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(Terminal.press('ctrlD'));
});

Then('endet die TUI mit Code {int}', async ({ treuhaender }, code: number) => {
	await treuhaender.attemptsTo(TerminalExit.awaited);
	await treuhaender.sees(Screen.exitCode).toBe(code);
});
