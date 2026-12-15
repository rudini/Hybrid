import { type Activity, type Actor, question } from './actor';
import { SendRequests } from './abilities';

// The Playwright layer under the tasks of an actor that is no person at the window: a web page in another tab
// that sends requests to Veilo's local server on its own.

const STATUS = 'last status';

export const Request = {
	to: (path: string, init: Parameters<SendRequests['to']>[1] = {}) =>
		(async (actor) => {
			actor.remember(STATUS, await actor.abilityTo(SendRequests).to(path, init));
		}) as Activity
};

export const Response = {
	status: question('the status of the last response', (actor: Actor) => actor.recall<number>(STATUS))
};
