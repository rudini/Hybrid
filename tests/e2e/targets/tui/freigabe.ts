import { screenTarget } from '../../screenplay/target';

// The review panel of the TUI (veilo/tui.py, _handle_review)

/** The note that a passage touching a placeholder cannot be replaced again (i18n review_is_token) */
export const refusedAgain = screenTarget('Hinweis «nicht nochmals ersetzen»', (lines) =>
	lines.filter((l) => /nicht nochmals ersetzen|cannot be replaced again/.test(l)));
