// Who wrote an answer. Pure functions, so they are unit-tested without a browser.
const NAMES = { groq: "Groq", gemini: "Gemini" };

export const llmName = (mode) => NAMES[mode] || "";

/** Label and tooltip under an answer. `configured` = a hosted model is set up, even if it didn't answer. */
export function writerLabel(mode, configured = false) {
  const name = llmName(mode);
  if (name) return { text: `Written by ${name}`, title: `Written by a language model on ${name} from the sources listed.`, hosted: true };
  return { text: "Quoted from sources", hosted: false, title: configured
    ? "No language model was available for this answer, so it is assembled from the best passages rather than written."
    : "No language model is configured, so this is assembled from the best passages rather than written." };
}

/** [value, note] for the status panel, from /health's llm_targets. */
export function answerStatus(targets = []) {
  if (!targets.length) return ["Quoted from sources", "No API key set"];
  const ready = targets.filter((t) => t.available);
  if (!ready.length) return ["Quoted from sources", "Free limits reached or keys rejected"];
  const spare = ready.length - 1;
  return [llmName(ready[0].provider), ready[0].model + (spare ? `, ${spare} backup${spare === 1 ? "" : "s"} ready` : "")];
}
