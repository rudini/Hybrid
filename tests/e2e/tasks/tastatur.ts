import type { Activity } from '../screenplay/actor';
import { Click, Press, Type } from '../screenplay/interactions';
import { TheCloud } from '../screenplay/stand-ins';
import { answerTab, questionField } from '../targets/web/frage';
import { waitForTheAnswer } from './frage';

export const typeTwoLinesAndSend = (first: string, second: string): Activity =>
	async (actor) =>
		actor.attemptsTo(
			Click.on(questionField),
			Type.text(first).into(questionField),
			Press.keyIn('Shift+Enter', questionField),
			Type.text(second).into(questionField),
			Press.keyIn('Enter', questionField)
		);

export const pressEscWhileAnswering: Activity = async (actor) => {
	await actor.sees(TheCloud.calls).toBeGreaterThan(0);
	await actor.attemptsTo(Press.key('Escape'));
};

export const arrowRightFromTheAnswerTab: Activity = async (actor) =>
	actor.attemptsTo(waitForTheAnswer, Click.on(answerTab('answer')), Press.keyIn('ArrowRight', answerTab('answer')));

/** Text typed, then ↑: an earlier question would replace it */
export const typeThenUp = (text: string): Activity => async (actor) =>
	actor.attemptsTo(waitForTheAnswer, Click.on(questionField), Type.text(text).into(questionField), Press.keyIn('ArrowUp', questionField));

export const pressDown: Activity = Press.keyIn('ArrowDown', questionField);
