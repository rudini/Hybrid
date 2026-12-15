import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';
import { theAnswer } from '../questions/frage';
import { ask } from '../tasks/frage';

const { When, Then } = createBdd(test);

When('der Treuhänder fragt {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.attemptsTo(ask(text));
});

Then('lautet die Antwort {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(theAnswer).toBe(text);
});
