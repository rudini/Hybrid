import { question } from '../screenplay/actor';
import { Attribute, Count, Text, Visibility } from '../screenplay/questions';
import { attachments, folderMessage, folderPanel, folderTile } from '../targets/web/ordner';

export const folderPanelMessage = Text.of(folderMessage);
export const folderPanelOpen = Visibility.of(folderPanel);
export const tileOf = (name: string) => Text.of(folderTile(name));
export const folderConnected = (name: string) =>
	question(`ob «${name}» verbunden ist`, async (actor) => (await Attribute.named('aria-pressed').of(folderTile(name)).answeredBy(actor)) === 'true');

/** The attachments as their chips read: a name, or a name and why it was not taken */
export const attached = question('die Anhänge', async (actor) =>
	(await Text.ofAll(attachments).answeredBy(actor)).map((chip) => chip.replace(/\s*×$/, '')));
export const attachmentCount = Count.of(attachments);
