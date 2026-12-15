import { expect } from '@playwright/test';
import { join } from 'node:path';
import { createBdd } from 'playwright-bdd';
import { PYTHON, REPO } from '../fixtures/veilo';
import { test } from '../fixtures/test';
import {
	apiKeyHint,
	apiKeyValue,
	connectionTestResult,
	editorResult,
	extensionResult,
	extensions,
	privateTerms,
	privateTermsMessage,
	releasedNames,
	settingsCanBeOpened,
	settingsMessage,
	settingsOpen
} from '../questions/einstellungen';
import { Document } from '../screenplay/questions';
import { TheCloud } from '../screenplay/stand-ins';
import {
	addExtensionNamed,
	addPrivateTerm,
	cancel,
	chooseCloud,
	chooseCloudModel,
	chooseLanguage,
	deleteExtension,
	enterApiKey,
	enterServerAddress,
	openTheSettings,
	removePrivateTerm,
	save,
	switchHistoryOn,
	switchStrictModeOn,
	takeBackRelease,
	testExtension,
	testTheLocalModel,
	trustTheDevice
} from '../tasks/einstellungen';

const { Given, When, Then } = createBdd(test);
const LONG = { timeout: 15000 };

/** The MCP server of Veilo's own tests (tests/fixtures/mcp_fixture.py), started over stdio */
const TEST_SERVER = { command: PYTHON, args: [join(REPO, 'tests/fixtures/mcp_fixture.py')] };

Given('{string} ist auf diesem Mac nicht installiert', async ({ veilo }, cli: string) => {
	veilo.cloudNotInstalled(cli);
});

Given('{string} ist ein privater Begriff', async ({ veilo }, name: string) => {
	veilo.setting('private_terms', [name]);
});

Given('der Name {string} ist für die Websuche freigegeben', async ({ veilo }, name: string) => {
	veilo.setting('public_names', [name]);
});

Given('der Testserver ist als MCP-Server {string} eingerichtet', async ({ veilo }, name: string) => {
	veilo.setting('mcp_servers', { [name]: TEST_SERVER });
});

When('der Treuhänder die Einstellungen öffnet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(openTheSettings);
});

When('der Treuhänder die Einstellungen schliesst', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(cancel);
});

When('der Treuhänder in den Einstellungen die Sprache {string} wählt und speichert', async ({ treuhaender }, label: string) => {
	await treuhaender.attemptsTo(chooseLanguage(label), save);
});

When('der Treuhänder in den Einstellungen die Sprache {string} wählt und abbricht', async ({ treuhaender }, label: string) => {
	await treuhaender.attemptsTo(chooseLanguage(label), cancel);
});

When('der Treuhänder in den Einstellungen die Online-KI {string} wählt und speichert', async ({ treuhaender }, label: string) => {
	await treuhaender.attemptsTo(chooseCloud(label), save);
});

When(
	'der Treuhänder in den Einstellungen die Online-KI {string} mit dem Modell {string} wählt und speichert',
	async ({ treuhaender }, label: string, model: string) => {
		await treuhaender.attemptsTo(chooseCloud(label), chooseCloudModel(model), save);
	}
);

When('der Treuhänder in den Einstellungen die Verbindung zum lokalen Modell testet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(testTheLocalModel);
});

When('der Treuhänder in den Einstellungen die Server-Adresse {string} einträgt', async ({ treuhaender }, url: string) => {
	await treuhaender.attemptsTo(enterServerAddress(url));
});

When('der Treuhänder in den Einstellungen die Server-Adresse {string} einträgt und speichert', async ({ treuhaender }, url: string) => {
	await treuhaender.attemptsTo(enterServerAddress(url), save);
});

When('der Treuhänder bestätigt, dass er dem Gerät vertraut, und speichert', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(trustTheDevice, save);
});

When('der Treuhänder in den Einstellungen den API-Key {string} einträgt und speichert', async ({ treuhaender }, key: string) => {
	await treuhaender.attemptsTo(enterApiKey(key), save);
	await treuhaender.sees(settingsOpen).toBe(false);
});

When('der Treuhänder in den Einstellungen den privaten Begriff {string} hinzufügt', async ({ treuhaender }, name: string) => {
	await treuhaender.attemptsTo(addPrivateTerm(name));
});

When('der Treuhänder in den Einstellungen den privaten Begriff {string} entfernt', async ({ treuhaender }, name: string) => {
	await treuhaender.attemptsTo(removePrivateTerm(name));
});

When('der Treuhänder in den Einstellungen die Freigabe für {string} zurücknimmt', async ({ treuhaender }, name: string) => {
	await treuhaender.attemptsTo(takeBackRelease(name));
});

When('der Treuhänder in den Einstellungen den strikten Modus einschaltet und speichert', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(switchStrictModeOn, save);
});

When('der Treuhänder in den Einstellungen den Verlauf einschaltet und speichert', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(switchHistoryOn, save);
	await treuhaender.sees(settingsOpen).toBe(false);
});

When('der Treuhänder unter «Erweitert» den Testserver als MCP-Server {string} hinzufügt', async ({ treuhaender }, name: string) => {
	await treuhaender.attemptsTo(addExtensionNamed('mcp', name, JSON.stringify(TEST_SERVER)));
});

When('der Treuhänder unter «Erweitert» den MCP-Server {string} mit {string} hinzufügt', async ({ treuhaender }, name: string, json: string) => {
	await treuhaender.attemptsTo(addExtensionNamed('mcp', name, json));
});

When('der Treuhänder den MCP-Server {string} testet', async ({ treuhaender }, name: string) => {
	await treuhaender.attemptsTo(testExtension(name));
});

When('der Treuhänder den MCP-Server {string} löscht und die Rückfrage bestätigt', async ({ treuhaender }, name: string) => {
	await treuhaender.attemptsTo(deleteExtension('mcp', name));
});

When(
	'der Treuhänder unter «Erweitert» den Skill {string} mit der Beschreibung {string} hinzufügt',
	async ({ treuhaender }, name: string, description: string) => {
		await treuhaender.attemptsTo(addExtensionNamed('skill', name, `---\nname: ${name}\ndescription: ${description}\n---\nSchritt für Schritt prüfen.\n`));
	}
);

When('der Treuhänder den Skill {string} löscht und die Rückfrage bestätigt', async ({ treuhaender }, name: string) => {
	await treuhaender.attemptsTo(deleteExtension('skill', name));
});

Then('sind die Einstellungen zu', async ({ treuhaender }) => {
	await treuhaender.sees(settingsOpen, LONG).toBe(false);
});

Then('melden die Einstellungen {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(settingsMessage, LONG).toContain(text);
});

Then('meldet der Verbindungstest {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(connectionTestResult, LONG).toBe(text);
});

Then('hat Veilo die Frage an {string} gestellt', async ({ treuhaender }, cli: string) => {
	await treuhaender.sees(TheCloud.clis, LONG).toContain(cli);
});

Then('hat Veilo bei der Online-KI das Modell {string} verlangt', async ({ treuhaender }, model: string) => {
	await treuhaender.sees(TheCloud.models, { timeout: 30000 }).toContain(model);
});

Then('ist das Feld API-Key leer und sagt {string}', async ({ treuhaender }, hint: string) => {
	await treuhaender.sees(apiKeyHint).toBe(hint);
	await treuhaender.sees(apiKeyValue).toBe('');
});

Then('kommt {string} nirgends auf der Seite vor', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(Document.everything).not.toContain(text);
});

Then('listen die Einstellungen den privaten Begriff {string}', async ({ treuhaender }, name: string) => {
	await treuhaender.sees(privateTerms).toContain(name);
});

Then('listen die Einstellungen keine privaten Begriffe', async ({ treuhaender }) => {
	await treuhaender.sees(privateTerms).toEqual([]);
});

Then('meldet die Liste der privaten Begriffe {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(privateTermsMessage).toBe(text);
});

Then('listen die Einstellungen keine freigegebenen Namen', async ({ treuhaender }) => {
	await treuhaender.sees(releasedNames).toEqual([]);
});

Then('lassen sich die Einstellungen nicht öffnen', async ({ treuhaender }) => {
	await treuhaender.sees(TheCloud.calls, LONG).toBeGreaterThan(0);
	await treuhaender.sees(settingsCanBeOpened).toBe(false);
});

Then('meldet der MCP-Server {string} {string}', async ({ treuhaender }, name: string, text: string) => {
	await treuhaender.sees(extensionResult(name), { timeout: 30000 }).toContain(text);
});

Then('meldet der Editor {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(editorResult).toBe(text);
});

Then('listen die Einstellungen keinen MCP-Server {string}', async ({ treuhaender }, name: string) => {
	await treuhaender.sees(extensions('mcp')).not.toContainEqual(expect.stringContaining(name));
});

Then('listen die Einstellungen den Skill {string} mit {string}', async ({ treuhaender }, name: string, description: string) => {
	await treuhaender.sees(extensions('skill'), LONG).toContainEqual(expect.stringMatching(new RegExp(`${name}.*${description.replace(/\./g, '\\.')}`)));
});

Then('listen die Einstellungen keinen Skill {string}', async ({ treuhaender }, name: string) => {
	await treuhaender.sees(extensions('skill')).not.toContainEqual(expect.stringContaining(name));
});
