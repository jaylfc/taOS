import { useState } from "react";

/** Keeps slow answers from replacing newer ones: a list is asked for on focus,
 *  after a change and by hand, and the answers may come back in any order. */
export class AnswerOrder {
  private asked = 0;
  private shown = 0;

  ask(): number {
    return ++this.asked;
  }

  /** True when this answer is newer than what is shown. */
  take(ask: number): boolean {
    if (ask <= this.shown) return false;
    this.shown = ask;
    return true;
  }

  /** After a change: everything asked for before it is out of date. */
  forget(): void {
    this.shown = this.asked;
  }
}

export function useAnswerOrder(): AnswerOrder {
  return useState(() => new AnswerOrder())[0];
}
