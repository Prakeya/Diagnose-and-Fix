import type { CSSProperties } from "react";

interface RollTextProps {
  text: string;
}

const splitLetters = (text: string) =>
  Array.from(text).map((char, index) => (
    <span
      key={index}
      className="fx-ch"
      style={{ "--i": index } as CSSProperties}
    >
      {char}
    </span>
  ));

/**
 * Render72-style staggered letter roll on parent link/button hover.
 * Screen readers read the text once; the incoming duplicate is aria-hidden.
 */
export function RollText({ text }: RollTextProps) {
  return (
    <span className="fx-roll">
      <span>{splitLetters(text)}</span>
      <span aria-hidden="true">{splitLetters(text)}</span>
    </span>
  );
}
