import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';
import { Attribute, Text } from '../screenplay/questions';
import { signInLink, signInMessage } from '../targets/web/einstellungen';
import { cancelTheSignIn, signInFromTheAlert, signInInTheSettings } from '../tasks/anmeldung';

const { Given, When, Then } = createBdd(test);
const LONG = { timeout: 15000 };

Given('der Treuhänder ist bei der Online-KI nicht angemeldet', async ({ veilo }) => {
	veilo.cloudLoggedIn(false);
});

Given('die Anmeldung bei der Online-KI schlägt fehl', async ({ veilo }) => {
	veilo.cloudLogin('fail');
});

Given('die Anmeldung bei der Online-KI wartet auf den Browser', async ({ veilo }) => {
	veilo.cloudLogin('wait');
});

When('der Treuhänder sich bei der Online-KI anmeldet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(signInFromTheAlert);
});

When('der Treuhänder sich in den Einstellungen neu anmeldet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(signInInTheSettings);
});

When('der Treuhänder die Anmeldung abbricht', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(cancelTheSignIn);
});

Then('melden die Einstellungen zur Anmeldung {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(Text.of(signInMessage), LONG).toContain(text);
});

Then('führt der Link zur Anmeldung nach {string}', async ({ treuhaender }, url: string) => {
	await treuhaender.sees(Attribute.named('href').of(signInLink), LONG).toBe(url);
});
