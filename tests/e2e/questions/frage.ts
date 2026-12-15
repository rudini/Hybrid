import { type Actor, question } from '../screenplay/actor';
import { throughSurface } from '../screenplay/abilities';
import { Attribute, Content, Count, Document, Rows, Text, Value, Visibility } from '../screenplay/questions';
import { Screen } from '../screenplay/terminal-interactions';
import {
	lastAlerts,
	lastAnswer,
	lastAnswerBusy,
	lastAnswerMarks,
	lastTurn_,
	privacyRows,
	privacyVerdict,
	questionField,
	sentTexts,
	sourceList,
	stepList,
	turns,
	webTool,
	filesKept as webFilesKept,
	filesChecked as webFilesChecked
} from '../targets/web/frage';
import { answerOf, filesChecked as tuiFilesChecked, filesKept as tuiFilesKept, turnFinished } from '../targets/tui/frage';

// The screen-reader hint inside a highlighted value is not part of what a sighted person reads
const withoutHints = (text: string | null) =>
	(text ?? '').replace(/\s*\((?:privater Wert, die Cloud sah nur einen Platzhalter|private value, the cloud only saw a placeholder)\)(?:\s+(?=[.,;:!?]))?/g, '');
const spaced = (text: string) => text.replace(/\s+/g, ' ').trim();

/** The last answer as the Treuhänder reads it, once it is finished (empty while it is being written) */
export const theAnswer = throughSurface({
	web: question('die Antwort', async (actor) =>
		(await Visibility.of(lastAnswerBusy).answeredBy(actor)) ? '' : withoutHints(await Text.of(lastAnswer).answeredBy(actor))),
	tui: question('die Antwort', async (actor) => {
		const lines = await Screen.of(turnFinished).answeredBy(actor);
		return lines.length ? spaced((await Screen.of(answerOf).answeredBy(actor)).join(' ')) : '';
	})
});

/** Whether the last answer is finished (also when it ended by a stop or an error) */
export const answerFinished = throughSurface({
	web: question('ob die Antwort fertig ist', async (actor) => !(await Visibility.of(lastAnswerBusy).answeredBy(actor))),
	tui: question('ob die Antwort fertig ist', async (actor) => (await Screen.of(turnFinished).answeredBy(actor)).length > 0)
});

/** What Veilo says about the last question: its alerts and notes on the web, everything after the input in the TUI */
export const whatVeiloSays = throughSurface({
	web: question('was Veilo zur letzten Frage meldet', async (actor) => spaced(withoutHints(await Text.of(lastTurn_).answeredBy(actor)))),
	tui: question('was Veilo zur letzten Frage meldet', async (actor) => spaced(await Screen.sinceLastInput.answeredBy(actor)))
});

export const alertsOfTheAnswer = Text.of(lastAlerts);

/** The values the answer highlights as put in on this Mac (the cloud only saw placeholders for them) */
export const highlightedValues = question('die hervorgehobenen Werte', async (actor: Actor) =>
	(await Text.ofAll(lastAnswerMarks).answeredBy(actor)).map(withoutHints));

export const answerCount = Count.of(turns);
export const privacyVerdictText = Text.of(privacyVerdict);
export const stepsShown = Text.of(stepList);

/** The sources of the answer: the cards on the web, the search lines in the TUI */
export const sourcesShown = throughSurface({
	web: question('die Quellen der Antwort', async (actor) => (await Content.ofAll(sourceList).answeredBy(actor)).join(' ')),
	tui: question('die Quellen der Antwort', async (actor) => spaced(await Screen.sinceLastInput.answeredBy(actor)))
});

/** The rows of «Erkannte private Werte»: real value, detected as, found in */
export const detectedValues = question('die erkannten privaten Werte', async (actor: Actor) =>
	(await Rows.of(privacyRows).answeredBy(actor)).map((cells) => cells.slice(0, 3).join(' | ')));

/** The texts that went to the cloud, character for character (inside the privacy box, also when folded) */
export const textsSent = Content.ofAll(sentTexts);

export const questionFieldValue = Value.of(questionField);
export const copiedTexts = Document.copied;

/** The files that stayed on the Mac and those that went to the cloud after the check, as the turn shows them */
export const filesKeptOnTheMac = throughSurface({
	web: question('die Dateien, die den Mac nicht verliessen', async (actor) => (await Content.ofAll(webFilesKept).answeredBy(actor)).join(' ')),
	tui: question('die Dateien, die den Mac nicht verliessen', async (actor) => (await Screen.of(tuiFilesKept).answeredBy(actor)).join(' '))
});
export const filesSentChecked = throughSurface({
	web: question('die Dateien, die geprüft an die Cloud gingen', async (actor) => (await Content.ofAll(webFilesChecked).answeredBy(actor)).join(' ')),
	tui: question('die Dateien, die geprüft an die Cloud gingen', async (actor) => (await Screen.of(tuiFilesChecked).answeredBy(actor)).join(' '))
});

/** Whether Veilo says web pages are off in this conversation (only search is left) */
export const webPagesLocked = throughSurface({
	web: question('ob Webseiten gesperrt sind', async (actor) => /nur Websuche|search only/.test((await Attribute.named('title').of(webTool).answeredBy(actor)) ?? '')),
	tui: question('ob Webseiten gesperrt sind', async (actor) => /Webseiten-Abruf gesperrt|Web page fetch/.test(await Screen.all.answeredBy(actor)))
});

/** Whether Veilo warns that a file went to the cloud unchecked (exception list upload_anyway) */
export const uncheckedFileWarned = throughSurface({
	web: question('ob Veilo vor einer ungeprüften Datei warnt', async (actor) =>
		/ging ungeprüft an die Cloud/.test((await Text.of(privacyVerdict).answeredBy(actor)) ?? '')),
	tui: question('ob Veilo vor einer ungeprüften Datei warnt', async (actor) =>
		/ungeprüft an Cloud \(upload_anyway\)/.test(spaced(await Screen.sinceLastInput.answeredBy(actor))))
});
