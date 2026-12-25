/** TeX or Typst could not be loaded. `detail` is what the system said, for whoever is asked for help. */
export class NotStarted extends Error {
  constructor(detail, program = "TeX") {
    super(`${program} failed to launch…`);
    this.program = program;
    this.detail = String(detail || "The system gave no reason.").trim();
  }
}

export const meaning = (program) =>
  program === "Pandoc" ? "Pandoc is the program that turns your document into other formats. It is part of this app, but it could not be loaded, so nothing was made. Your text is saved." :
  `${program} is the program that turns your source into a PDF. It is part of this app, but it could not be loaded, so nothing was compiled. ` +
  "The cause is not a mistake in your document, and your text is saved.";

export const steps = (program) => [
  program === "Pandoc" ? "Try it again." : "Tap Compile again.",
  "Close other apps, then close OpenTeX and open it again." + (program === "TeX" ? " TeX needs about 1.2 GB of free memory, which an older tablet may not have to spare." : ""),
  "Restart the tablet.",
  "If it still fails, a part of the app may be damaged: install OpenTeX again. First hold each project’s card and choose “Share as .zip”, because deleting the app deletes its projects.",
];

export const REPORT = "https://github.com/SevenAteNein/OpenTeX/issues";
