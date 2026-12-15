import { join } from 'node:path';
import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';
import { attached, attachmentCount, folderConnected, folderPanelMessage, folderPanelOpen, tileOf } from '../questions/ordner';
import { attach, chooseAFolder, dropOnThePage, followTheFirstRunHint, openTheFolders, removeTheAttachment, toggleTheFolder } from '../tasks/ordner';

const { Given, When, Then } = createBdd(test);

Given('der Treuhänder wählt im macOS-Dialog den Ordner {string}', async ({ veilo }, path: string) => {
	if (path) veilo.folder(path);
	veilo.picker(join(veilo.home, path));
});

Given('der Treuhänder bricht den macOS-Dialog ab', async ({ veilo }) => {
	veilo.picker(null);
});

Given('der Treuhänder hat die Datei {string} mit {string}', async ({ veilo }, name: string, content: string) => {
	veilo.file(name, content);
});

Given('die Online-KI listet bei {string} alle Dateien auf und antwortet {string}', async ({ veilo }, when: string, answer: string) => {
	veilo.cloudAnswers(when, [{ tool: 'list_files', args: { pattern: '**/*' } }, { say: answer }]);
});

When('der Treuhänder die Ordner öffnet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(openTheFolders);
});

When('der Treuhänder den Ordner {string} verbindet', async ({ treuhaender }, name: string) => {
	await treuhaender.attemptsTo(toggleTheFolder(name));
});

When('der Treuhänder den Ordner {string} trennt', async ({ treuhaender }, name: string) => {
	await treuhaender.attemptsTo(toggleTheFolder(name));
});

When('der Treuhänder einen Ordner wählt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(chooseAFolder);
});

When('der Treuhänder dem Hinweis «Ordner verbinden» folgt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(followTheFirstRunHint);
});

When('der Treuhänder die Datei {string} anhängt', async ({ treuhaender, veilo }, name: string) => {
	await treuhaender.attemptsTo(attach(veilo.outside(name)));
});

When('der Treuhänder die Datei {string} mit {string} in die Seite zieht', async ({ treuhaender }, name: string, content: string) => {
	await treuhaender.attemptsTo(dropOnThePage(name, content));
});

When('der Treuhänder den Anhang {string} entfernt', async ({ treuhaender }, name: string) => {
	await treuhaender.sees(attached).toContain(name);
	await treuhaender.attemptsTo(removeTheAttachment(name));
});

Then('bietet Veilo den Ordner {string} zum Verbinden an', async ({ treuhaender }, name: string) => {
	await treuhaender.sees(tileOf(name)).toContain('Verbinden');
});

Then('sagt der Ordner-Bereich {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(folderPanelMessage).toBe(text);
});

Then('ist der Ordner {string} verbunden', async ({ treuhaender }, name: string) => {
	await treuhaender.sees(folderConnected(name)).toBe(true);
});

Then('sind die Ordner offen', async ({ treuhaender }) => {
	await treuhaender.sees(folderPanelOpen).toBe(true);
});

Then('sind die Ordner zu', async ({ treuhaender }) => {
	await treuhaender.sees(folderPanelOpen).toBe(false);
});

Then('ist {string} angehängt', async ({ treuhaender }, name: string) => {
	await treuhaender.sees(attached).toContain(name);
});

Then('meldet der Anhang {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(attached).toContain(text);
});

Then('ist nichts angehängt', async ({ treuhaender }) => {
	await treuhaender.sees(attachmentCount).toBe(0);
});
