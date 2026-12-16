import type { Activity } from '../screenplay/actor';
import { throughSurface } from '../screenplay/abilities';
import { Click, Select } from '../screenplay/interactions';
import { Terminal } from '../screenplay/terminal-interactions';
import { approveButton, replaceSelection, reviewText } from '../targets/web/freigabe';

// The TUI asks with its own prompt («›»), not the input line: answers are typed, so the mark of the question stays
const REVIEW_PROMPT = 'Stelle ersetzen';
const ASK_TERM = 'zusätzlich ersetzt werden soll';
const ASK_ALWAYS = 'immer ersetzen?';

const typeTheTerm = (term: string): Activity => async (actor) =>
	actor.attemptsTo(Terminal.waitFor(REVIEW_PROMPT, 30000), Terminal.type('e\r'), Terminal.waitFor(ASK_TERM), Terminal.type(`${term}\r`));

/** Marks a passage in the text under review, as the Treuhänder selects it, without replacing it yet */
export const markInTheReview = (term: string) =>
	throughSurface({
		web: Select.text(term).in(reviewText),
		tui: typeTheTerm(term)
	});

/** Marks a passage in the text under review and has it replaced as well before sending (not for future conversations) */
export const replaceInTheReview = (term: string) =>
	throughSurface({
		web: async (actor) => actor.attemptsTo(Select.text(term).in(reviewText), Click.on(replaceSelection)),
		tui: async (actor) => actor.attemptsTo(typeTheTerm(term), Terminal.waitFor(ASK_ALWAYS), Terminal.type('n\r'))
	});

/** Sends the text under review to the cloud */
export const approveTheText = throughSurface<Activity>({
	web: Click.on(approveButton),
	tui: async (actor) => actor.attemptsTo(Terminal.waitFor(REVIEW_PROMPT, 30000), Terminal.type('s\r'))
});
