import { target } from '../../screenplay/target';

// The folder panel under the question field and the attachments above it (hybrid/ui.html: #folderpanel, #attached)

export const foldersButton = target('Ordner', (page) => page.locator('#foldersbtn'));
export const folderPanel = target('Ordner-Bereich', (page) => page.locator('#folderpanel'));
export const folderMessage = target('Meldung des Ordner-Bereichs', (page) => page.locator('#fmsg'));
export const folderTile = (name: string) =>
	target(`Kachel «${name}»`, (page) => page.locator('#fgrid .ftile').filter({ has: page.locator('.fname', { hasText: new RegExp(`^${name}$`) }) }));
export const chooseFolder = target('«Ordner wählen …»', (page) => page.locator('#choosefolder'));
export const firstRunButton = target('«Ordner verbinden» im Hinweis', (page) => page.locator('#fr-btn'));

export const fileInput = target('Dateiauswahl für Anhänge', (page) => page.locator('#file'));
export const attachments = target('Anhänge', (page) => page.locator('#attached .filechip'));
export const removeAttachment = (name: string) =>
	target(`× von «${name}»`, (page) => page.locator('#attached .filechip').filter({ hasText: name }).locator('.chipx'));
