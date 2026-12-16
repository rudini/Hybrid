import { expect } from '@playwright/test';
import { createBdd } from 'playwright-bdd';
import { test } from '../fixtures/test';
import {
	answerFinished,
	copiedTexts,
	detectedValues,
	filesKeptOnTheMac,
	filesSentChecked,
	highlightedValues,
	privacyVerdictText,
	questionFieldValue,
	sourcesShown,
	stepsShown,
	textsSent,
	theAnswer,
	uncheckedFileWarned,
	webPagesLocked,
	whatVeiloSays
} from '../questions/frage';
import { TheCloud } from '../screenplay/stand-ins';
import {
	ask,
	askAfterTheAnswer,
	askAgain,
	askInASecondWindow,
	askOverTwoLines,
	chooseTheTool,
	command,
	copyTheAnswer,
	interruptWithCtrlC,
	lookAtTheSteps,
	openThePrivacyDetails,
	recallTheLastQuestion,
	releaseTheName,
	stopTheAnswer,
	waitForTheAnswer
} from '../tasks/frage';

const { When, Then } = createBdd(test);
const spaced = (text: string) => text.replace(/\s+/g, ' ').trim();
const LONG = { timeout: 30000 };

When('der Treuhänder fragt {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.attemptsTo(ask(text));
});

When('der Treuhänder nach der Antwort fragt {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.attemptsTo(askAfterTheAnswer(text));
});

When('der Treuhänder {string} eingibt', async ({ treuhaender }, line: string) => {
	await treuhaender.attemptsTo(command(line));
});

When('der Treuhänder die Antwort stoppt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(stopTheAnswer);
});

When('der Treuhänder Ctrl+C drückt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(interruptWithCtrlC);
});

When('der Treuhänder die Frage nochmals stellt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(askAgain);
});

When('der Treuhänder die Schritte der Antwort ansieht', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(lookAtTheSteps);
});

When('der Treuhänder die Antwort kopiert', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(copyTheAnswer);
});

When('der Treuhänder die Details des Datenschutz-Kastens öffnet', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(openThePrivacyDetails);
});

When('der Treuhänder {string} im Datenschutz-Kasten nicht mehr ersetzen lässt', async ({ treuhaender }, value: string) => {
	await treuhaender.attemptsTo(releaseTheName(value));
});

When('der Treuhänder im leeren Fragefeld die Pfeiltaste nach oben drückt', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(recallTheLastQuestion);
});

When('der Treuhänder das Werkzeug {string} wählt', async ({ treuhaender }, name: string) => {
	await treuhaender.attemptsTo(chooseTheTool(name));
});

When('der Treuhänder in einem zweiten Fenster fragt {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.attemptsTo(askInASecondWindow(text));
});

When('der Treuhänder {string} tippt, Esc+Enter drückt und {string} sendet', async ({ treuhaender }, first: string, second: string) => {
	await treuhaender.attemptsTo(askOverTwoLines(first, second));
});

Then('lautet die Antwort {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(theAnswer, LONG).toBe(text);
});

Then('enthält die Antwort {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(theAnswer, LONG).toContain(text);
});

Then('hat die Online-KI die Frage {string} erhalten', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(TheCloud.prompts).toContain(text.replace(/\\n/g, '\n'));
});

Then('hat die Online-KI nirgends {string} erhalten', async ({ treuhaender }, text: string) => {
	await treuhaender.attemptsTo(waitForTheAnswer);
	await treuhaender.sees(TheCloud.calls).toBeGreaterThan(0);
	await treuhaender.sees(TheCloud.everything).not.toContain(text);
});

Then('hat die Online-KI nichts erhalten', async ({ treuhaender }) => {
	await treuhaender.sees(answerFinished, LONG).toBe(true);
	await treuhaender.sees(TheCloud.calls).toBe(0);
});

Then('hat die Online-KI {int} Fragen erhalten', async ({ treuhaender }, n: number) => {
	await treuhaender.sees(TheCloud.calls, LONG).toBe(n);
});

Then('setzt die Online-KI das Gespräch fort', async ({ treuhaender }) => {
	await treuhaender.sees(TheCloud.resumed).toBe(true);
});

Then('hat Veilo der Online-KI {string} verweigert', async ({ treuhaender }, tool: string) => {
	await treuhaender.sees(TheCloud.refusedTools, LONG).toContain(tool);
});

When('Veilo während der Antwort unerwartet endet', async ({ treuhaender, veilo }) => {
	await treuhaender.sees(TheCloud.calls).toBeGreaterThan(0);
	await veilo.stop('SIGKILL');
});

When('Veilo unerwartet endet', async ({ veilo }) => {
	await veilo.stop('SIGKILL');
});

Then('meldet Veilo {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(whatVeiloSays, LONG).toContain(text);
});

Then('meldet Veilo im zweiten Fenster {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(whatVeiloSays, LONG).toContain(text);
});

Then('meldet Veilo, dass das lokale Modell nicht erreichbar ist', async ({ treuhaender }) => {
	await treuhaender.sees(whatVeiloSays, LONG).toMatch(/lokales? Modell (ist )?nicht erreichbar/i);
});

Then('zeigt Veilo, dass die Antwort abgebrochen wurde', async ({ treuhaender }) => {
	await treuhaender.sees(whatVeiloSays, LONG).toMatch(/abgebrochen/i);
});

Then('kann der Treuhänder weiter fragen', async ({ treuhaender }) => {
	await treuhaender.attemptsTo(askAfterTheAnswer('Wie hoch ist die Mehrwertsteuer?'));
	await treuhaender.sees(theAnswer, LONG).toBe('Antwort der Online-KI auf: Wie hoch ist die Mehrwertsteuer?');
});

Then('bleibt die Datei {string} auf dem Mac', async ({ treuhaender }, file: string) => {
	await treuhaender.attemptsTo(waitForTheAnswer);
	await treuhaender.sees(filesKeptOnTheMac).toContain(file);
});

Then('ging die Datei {string} geprüft an die Online-KI', async ({ treuhaender }, file: string) => {
	await treuhaender.attemptsTo(waitForTheAnswer);
	await treuhaender.sees(filesSentChecked).toContain(file);
});

Then('zeigen die Schritte {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(stepsShown).toContain(text);
});

Then('zeigt die TUI den Schritt {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(whatVeiloSays, LONG).toContain(text);
});

Then('zeigt die TUI {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(whatVeiloSays, LONG).toContain(spaced(text));
});

Then('nennt die Antwort die Quelle {string}', async ({ treuhaender }, host: string) => {
	await treuhaender.attemptsTo(waitForTheAnswer);
	await treuhaender.sees(sourcesShown).toContain(host);
});

Then('sagt Veilo, dass in diesem Gespräch nur noch die Websuche geht', async ({ treuhaender }) => {
	await treuhaender.sees(webPagesLocked, LONG).toBe(true);
});

Then('hebt die Antwort {string} als auf dem Mac eingesetzt hervor', async ({ treuhaender }, value: string) => {
	await treuhaender.sees(highlightedValues, LONG).toContain(value);
});

Then('sagt der Datenschutz-Kasten {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(privacyVerdictText, LONG).toBe(text);
});

Then('zeigt der Datenschutz-Kasten als gesendet {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(textsSent).toContainEqual(expect.stringContaining(text));
});

Then('zeigt der Datenschutz-Kasten {string} als {string} aus {string}', async ({ treuhaender }, value: string, kind: string, source: string) => {
	await treuhaender.sees(detectedValues).toContain(`${value} | ${kind} | ${source}`);
});

Then('hat der Treuhänder {string} kopiert', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(copiedTexts).toContainEqual(expect.stringContaining(text));
});

Then('steht im Fragefeld {string}', async ({ treuhaender }, text: string) => {
	await treuhaender.sees(questionFieldValue).toBe(text);
});

Then('warnt Veilo, dass eine Datei ungeprüft an die Online-KI ging', async ({ treuhaender }) => {
	await treuhaender.sees(uncheckedFileWarned, LONG).toBe(true);
});
