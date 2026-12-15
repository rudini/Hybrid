import type { Activity } from '../screenplay/actor';
import { Click } from '../screenplay/interactions';
import { signInCancel, signInButton } from '../targets/web/einstellungen';
import { signInFromTheAnswer } from '../targets/web/frage';
import { openTheSettings } from './einstellungen';

export const signInFromTheAlert: Activity = Click.on(signInFromTheAnswer);
export const signInInTheSettings: Activity = async (actor) => actor.attemptsTo(openTheSettings, Click.on(signInButton));
export const cancelTheSignIn: Activity = Click.on(signInCancel);
