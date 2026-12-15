import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';
import { Response } from '../screenplay/requests';
import { TheCloud } from '../screenplay/stand-ins';
import { askWithoutKey, fetchUnderHost, fetchWithTheWindowsKey, fetchWithoutKey } from '../tasks/sicherheit';
import { openVeilo } from '../tasks/startseite';

const { Given, When, Then } = createBdd(test);

Given('Veilo läuft für den Treuhänder', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(openVeilo);
});

When('eine fremde Webseite {string} ohne Schlüssel abruft', async ({ fremdeWebseite }, path: string) => {
	await fremdeWebseite.attemptsTo(fetchWithoutKey(path));
});

When('eine fremde Webseite {string} mit dem Schlüssel des Fensters abruft', async ({ fremdeWebseite }, path: string) => {
	await fremdeWebseite.attemptsTo(fetchWithTheWindowsKey(path));
});

When('eine fremde Webseite {string} unter dem Host {string} abruft', async ({ fremdeWebseite }, path: string, host: string) => {
	await fremdeWebseite.attemptsTo(fetchUnderHost(path, host));
});

When('eine fremde Webseite {string} abruft', async ({ fremdeWebseite }, path: string) => {
	await fremdeWebseite.attemptsTo(fetchWithTheWindowsKey(path));
});

When('eine fremde Webseite ohne Schlüssel eine Frage an {string} sendet', async ({ fremdeWebseite }, path: string) => {
	if (path !== '/ask') throw new Error(`Fragen gehen an /ask, nicht an ${path}`);
	await fremdeWebseite.attemptsTo(askWithoutKey);
});

Then('lehnt Veilo mit {int} ab', async ({ fremdeWebseite }, status: number) => {
	await fremdeWebseite.sees(Response.status).toBe(status);
});

Then('antwortet Veilo mit {int}', async ({ fremdeWebseite }, status: number) => {
	await fremdeWebseite.sees(Response.status).toBe(status);
});

Then('hat die Online-KI nichts bekommen', async ({ fremdeWebseite }) => {
	await fremdeWebseite.sees(TheCloud.calls).toBe(0);
});
