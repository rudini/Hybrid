import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';
import { tabChosen } from '../questions/tastatur';
import { arrowRightFromTheAnswerTab, pressDown, pressEscWhileAnswering, typeThenUp, typeTwoLinesAndSend } from '../tasks/tastatur';

const { When, Then } = createBdd(test);

When('der Treuhänder {string} tippt, Shift+Enter drückt, {string} tippt und Enter drückt', async ({ treuhaender }, first: string, second: string) => {
	await treuhaender.attemptsTo(typeTwoLinesAndSend(first, second));
});

When('der Treuhänder während der Antwort Esc drückt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(pressEscWhileAnswering);
});

When('der Treuhänder im Reiter «Antwort» die Pfeiltaste nach rechts drückt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(arrowRightFromTheAnswerTab);
});

When('der Treuhänder nach der Antwort {string} tippt und ↑ drückt', async ({ treuhaender }, text: string) => {
	await treuhaender.attemptsTo(typeThenUp(text));
});

When('der Treuhänder die Pfeiltaste nach unten drückt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(pressDown);
});

Then('ist der Reiter {string} gewählt', async ({ treuhaender }, name: string) => {
	await treuhaender.sees(tabChosen(name)).toBe(true);
});
