import { screenTarget } from '../../screenplay/target';

// Places in the TUI's output after a question (hybrid/tui.py, run_turn and _print_turn_footer)

/** The footer that ends every turn */
export const turnFinished = screenTarget('Abschluss der Runde', (lines) => lines.filter((l) => /Datenschutz:|Privacy:|Abgebrochen\.|Nicht gesendet/.test(l)));

/** The streamed answer of the cloud: after its header («◆ Claude …») up to the footer, without tool lines */
export const answerOf = screenTarget('Antwort', (lines) => {
	const start = lines.findIndex((l) => /^◆ /.test(l));
	const end = lines.findIndex((l) => /^🛡 /.test(l));
	return lines
		.slice(start + 1, end < 0 ? undefined : end)
		.filter((l) => l.trim() && !/^\s*[⏺●◆│╭╰─┃•▸✓✗⚠🛡]/.test(l));
});

/** Tool lines: a file that stayed on the Mac («🛡 BLEIBT LOKAL … name») and one that went out checked («→ AN CLOUD name») */
export const filesKept = screenTarget('Dateien, die lokal blieben', (lines) => lines.filter((l) => /BLEIBT LOKAL|STAYS LOCAL/.test(l)));
export const filesChecked = screenTarget('Dateien, die an die Cloud gingen', (lines) => lines.filter((l) => /AN CLOUD|TO CLOUD/.test(l)));
