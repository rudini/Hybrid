import { MacAppState } from '../screenplay/mac-app';

// What Veilo.app did: its menu beeped, it showed an alert, saved a file or opened a link in the default browser
export const menuBeeped = MacAppState.menuBeeped;
export const dockAlert = MacAppState.dockAlert;
export const savedFiles = MacAppState.savedFiles;
export const savedTexts = MacAppState.savedTexts;
export const openedInBrowser = MacAppState.openedInBrowser;
