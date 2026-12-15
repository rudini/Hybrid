import { target } from '../../screenplay/target';

// The page around the conversation: the start page, the sidebar, the composer's tools (hybrid/ui.html: #hero, #side, #form)

export const heroHeading = target('Überschrift der Startseite', (page) => page.locator('#hero h1'));
export const sidebar = target('Seitenleiste', (page) => page.locator('#side'));
export const gateBadge = target('Anzeige der Prüfung', (page) => page.locator('.gate'));
export const firstRunHint = target('Hinweis für den ersten Start', (page) => page.locator('#firstrun'));
export const menuButton = target('Menü', (page) => page.locator('#menubtn'));
export const newConversation = target('Neues Gespräch', (page) => page.locator('#new'));
export const localOnlySwitch = target('Schalter «Nur lokal»', (page) => page.locator('#privmode'));
export const summaryTip = target('Tipp zum Zusammenfassen', (page) => page.locator('#sumtip'));
export const summaryTipGo = target('«Auf Nur lokal umschalten»', (page) => page.locator('#sumtip-go'));
