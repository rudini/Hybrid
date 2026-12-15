import { throughSurface } from '../screenplay/abilities';
import { Click, Enter } from '../screenplay/interactions';
import { Terminal } from '../screenplay/terminal-interactions';
import { questionField, sendButton } from '../targets/web/frage';

/** A question to Veilo, sent as the Treuhänder sends it: typed and sent off */
export const ask = (text: string) =>
	throughSurface({
		web: async (actor) => actor.attemptsTo(Enter.theValue(text).into(questionField), Click.on(sendButton)),
		tui: Terminal.submit(text)
	});
