import type { Activity } from '../screenplay/actor';
import { Click, Drop, Upload } from '../screenplay/interactions';
import { Visibility } from '../screenplay/questions';
import { chooseFolder, firstRunButton, fileInput, folderPanel, folderTile, foldersButton, removeAttachment } from '../targets/web/ordner';

export const openTheFolders: Activity = async (actor) => {
	if (!(await actor.answer(Visibility.of(folderPanel)))) await actor.attemptsTo(Click.on(foldersButton));
};

/** A click on a folder's tile: it connects a folder that is not connected and disconnects one that is */
export const toggleTheFolder = (name: string): Activity => async (actor) => actor.attemptsTo(openTheFolders, Click.on(folderTile(name)));

export const chooseAFolder: Activity = async (actor) => actor.attemptsTo(openTheFolders, Click.on(chooseFolder));
export const followTheFirstRunHint: Activity = Click.on(firstRunButton);

export const attach = (path: string): Activity => Upload.files([path]).with(fileInput);
export const dropOnThePage = (name: string, content: string): Activity => Drop.files([{ name, content }]);
export const removeTheAttachment = (name: string): Activity => Click.on(removeAttachment(name));
