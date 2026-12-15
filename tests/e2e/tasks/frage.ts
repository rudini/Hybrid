import type { Activity } from '../screenplay/actor';
import { throughSurface } from '../screenplay/abilities';
import { Click, Clipboard, Enter, Open, Press } from '../screenplay/interactions';
import { TheCloud } from '../screenplay/stand-ins';
import { Terminal } from '../screenplay/terminal-interactions';
import { answerFinished } from '../questions/frage';
import {
	lastCopy,
	lastRetry,
	privacyBox,
	privacySummary,
	questionField,
	releaseButton,
	sendButton,
	stepsTab,
	summaryTool,
	webTool
} from '../targets/web/frage';
import { Attribute } from '../screenplay/questions';

/** A question to Veilo, sent as the Treuhänder sends it: typed and sent off */
export const ask = (text: string) =>
	throughSurface({
		web: async (actor) => actor.attemptsTo(Enter.theValue(text).into(questionField), Click.on(sendButton)),
		tui: Terminal.submit(text)
	});

/** Waits for the answer being written to be finished (also when it ends with an error or a stop) */
export const waitForTheAnswer = throughSurface<Activity>({
	web: async (actor) => {
		await actor.sees(answerFinished, { timeout: 30000 }).toBe(true);
	},
	tui: Terminal.idle
});

export const askAfterTheAnswer = (text: string): Activity => async (actor) =>
	actor.attemptsTo(waitForTheAnswer, ask(text));

/** Something the TUI understands as a command (`/privacy`, `/status` …), once it is free for it */
export const command = (line: string): Activity => async (actor) =>
	actor.attemptsTo(Terminal.idle, Terminal.submit(line));

/** Stops the answer the cloud is writing: the stop button on the web, Esc in the TUI */
export const stopTheAnswer = throughSurface<Activity>({
	web: async (actor) => {
		await actor.sees(TheCloud.calls).toBeGreaterThan(0);
		await actor.attemptsTo(Click.on(sendButton));
	},
	tui: async (actor) => {
		await actor.sees(TheCloud.calls).toBeGreaterThan(0);
		await actor.attemptsTo(Terminal.press('esc'));
	}
});

export const interruptWithCtrlC: Activity = async (actor) => {
	await actor.sees(TheCloud.calls).toBeGreaterThan(0);
	await actor.attemptsTo(Terminal.press('ctrlC'));
};

export const askAgain: Activity = async (actor) => actor.attemptsTo(Click.on(lastRetry));

export const lookAtTheSteps: Activity = async (actor) => actor.attemptsTo(waitForTheAnswer, Click.on(stepsTab));

export const copyTheAnswer: Activity = async (actor) =>
	actor.attemptsTo(waitForTheAnswer, Clipboard.allowWriting, Click.on(lastCopy));

export const openThePrivacyDetails: Activity = async (actor) => {
	await actor.attemptsTo(waitForTheAnswer);
	if ((await actor.answer(Attribute.named('open').of(privacyBox))) === null) await actor.attemptsTo(Click.on(privacySummary));
};

/** «Nicht ersetzen»: a public name goes out as typed from now on, and the question is asked again */
export const releaseTheName = (value: string): Activity => async (actor) =>
	actor.attemptsTo(openThePrivacyDetails, Click.on(releaseButton(value)));

export const recallTheLastQuestion: Activity = async (actor) =>
	actor.attemptsTo(waitForTheAnswer, Enter.theValue('').into(questionField), Press.keyIn('ArrowUp', questionField));

export const chooseTheTool = (name: string): Activity => async (actor) =>
	actor.attemptsTo(Click.on(name === 'Im Web suchen' ? webTool : summaryTool));

export const askInASecondWindow = (text: string): Activity => async (actor) =>
	actor.attemptsTo(Open.inNewWindow, ask(text));

/** A question over several lines in the TUI: Esc+Enter starts a new line */
export const askOverTwoLines = (first: string, second: string): Activity => Terminal.submit(`${first}\n${second}`);
