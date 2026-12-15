import { type Actor, question } from './actor';
import { ObserveTheStandIns } from './abilities';

// What left the Mac, seen from the other side: the cloud stand-in writes down every prompt, tool result and search
// it received (tests/e2e/stack/fake_cloud.py), the local model stand-in every request. Like a mail catcher in a web
// app's tests: the only way to check what Veilo actually sent, not what it shows.

const veilo = (actor: Actor) => actor.abilityTo(ObserveTheStandIns).veilo;

export const TheCloud = {
	prompts: question('the prompts the cloud received', (actor: Actor) =>
		veilo(actor).seen().filter((s) => s.kind === 'prompt').map((s) => s.text)),
	/** Everything the cloud received: prompts, tool results, searches */
	everything: question('everything the cloud received', (actor: Actor) =>
		veilo(actor).seen().filter((s) => s.kind !== 'blocked').map((s) => s.text).join('\n')),
	toolResults: question('the tool results the cloud received', (actor: Actor) =>
		veilo(actor).seen().filter((s) => s.kind === 'tool_result').map((s) => s.text)),
	refusedTools: question('the tools Veilo refused the cloud', (actor: Actor) =>
		veilo(actor).seen().filter((s) => s.kind === 'blocked').map((s) => s.tool)),
	fetched: question('the web pages the cloud opened', (actor: Actor) =>
		veilo(actor).seen().filter((s) => s.kind === 'web_fetch').map((s) => s.text)),
	calls: question('how often the cloud was started', (actor: Actor) =>
		veilo(actor).seen().filter((s) => s.kind === 'prompt').length),
	clis: question('the cloud services that were asked', (actor: Actor) =>
		veilo(actor).seen().filter((s) => s.kind === 'prompt').map((s) => s.cli)),
	models: question('the models the cloud was asked to use', (actor: Actor) =>
		veilo(actor).seen().filter((s) => s.kind === 'prompt').map((s) => s.model)),
	resumed: question('whether the last prompt continued the conversation', (actor: Actor) =>
		veilo(actor).seen().filter((s) => s.kind === 'prompt').at(-1)?.resume ?? false)
};

export const TheLocalModel = {
	requests: question('how many requests the local model got', (actor: Actor) => veilo(actor).localSeen().length),
	given: question('what the local model was given', (actor: Actor) => veilo(actor).localSeen().join('\n'))
};

export const TheMac = {
	/** Files under ~/.hybrid starting with a prefix: uploads-… (raw copies), conversations, audit.jsonl */
	filesIn: (prefix: string) =>
		question(`the files in ~/.hybrid named ${prefix}…`, (actor: Actor) => veilo(actor).hybridFiles(prefix)),
	savedConfig: question('the saved configuration', (actor: Actor) => veilo(actor).savedConfig()),
	veiloRunning: question('whether Veilo still runs', (actor: Actor) => veilo(actor).running)
};
