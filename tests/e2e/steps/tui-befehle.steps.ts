import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';
import { tuiExitCode } from '../questions/tui';
import { pressCtrlDOnAnEmptyLine, waitForTheTuiToEnd } from '../tasks/tui';

const { When, Then } = createBdd(test);

When('der Treuhänder in der leeren Eingabe Ctrl+D drückt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(pressCtrlDOnAnEmptyLine);
});

Then('endet die TUI mit Code {int}', async ({ treuhaender }, code: number) => {
	await treuhaender.attemptsTo(waitForTheTuiToEnd);
	await treuhaender.sees(tuiExitCode).toBe(code);
});
