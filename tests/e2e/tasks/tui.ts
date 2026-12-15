import type { Activity } from '../screenplay/actor';
import { Terminal, TerminalExit } from '../screenplay/terminal-interactions';

export const startTheTui: Activity = Terminal.start;
export const pressShiftTab: Activity = Terminal.press('shiftTab');
export const pressCtrlDOnAnEmptyLine: Activity = Terminal.press('ctrlD');
export const waitForTheTuiToEnd: Activity = TerminalExit.awaited;
