import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';
import { tuiExitCode } from '../questions/tui';
import { TheMac } from '../screenplay/stand-ins';
import { pressCtrlDOnAnEmptyLine, waitForTheTuiToEnd } from '../tasks/tui';

const { When, Then } = createBdd(test);

When('der Treuhänder in der leeren Eingabe Ctrl+D drückt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(pressCtrlDOnAnEmptyLine);
});

Then('endet die TUI mit Code {int}', async ({ treuhaender }, code: number) => {
	await treuhaender.attemptsTo(waitForTheTuiToEnd);
	await treuhaender.sees(tuiExitCode).toBe(code);
});

Then('steht in der gespeicherten Konfiguration {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(TheMac.savedConfig).toContain(text);
});

Then('steht in der gespeicherten Konfiguration nicht {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(TheMac.savedConfig).toContain('local_url');
	await treuhaender.sees(TheMac.savedConfig).not.toContain(text);
});
