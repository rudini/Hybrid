import { question } from '../screenplay/actor';
import { throughSurface } from '../screenplay/abilities';
import { Count, Text, Visibility } from '../screenplay/questions';
import { Screen } from '../screenplay/terminal-interactions';
import { lastAnswer, lastAnswerBusy, lastAnswerMarks, turns } from '../targets/web/frage';
import { answerOf, turnFinished } from '../targets/tui/frage';

// The screen-reader hint inside a highlighted value is not part of what a sighted person reads
const withoutHints = (text: string | null) =>
	(text ?? '').replace(/\s*\((?:privater Wert, die Cloud sah nur einen Platzhalter|private value, the cloud only saw a placeholder)\)/g, '');

/** The last answer as the Treuhänder reads it, once it is finished (empty while it is being written) */
export const theAnswer = throughSurface({
	web: question('die Antwort', async (actor) =>
		(await Visibility.of(lastAnswerBusy).answeredBy(actor)) ? '' : withoutHints(await Text.of(lastAnswer).answeredBy(actor))),
	tui: question('die Antwort', async (actor) => {
		const lines = await Screen.of(turnFinished).answeredBy(actor);
		return lines.length ? (await Screen.of(answerOf).answeredBy(actor)).join(' ').replace(/\s+/g, ' ').trim() : '';
	})
});

/** The values the answer highlights as put in on this Mac (the cloud only saw placeholders for them) */
export const highlightedValues = Text.ofAll(lastAnswerMarks);

export const answerCount = Count.of(turns);
