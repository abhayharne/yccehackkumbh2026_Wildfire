// Gloss chips: the signs the patient will see, in signing order. Text nodes only.
export function renderChips(box, sentences, unknown = []) {
  const chips = [];
  box.replaceChildren();
  const add = (text, className, title) => {
    const span = document.createElement('span');
    span.className = 'chip ' + className;
    span.textContent = text;
    if (title) span.title = title;
    box.append(span);
    return span;
  };
  sentences.forEach((sentence, index) => {
    if (index) add('|', 'sep');
    for (const g of sentence.glosses) chips.push(add(g, 'sign'));
    if (sentence.questionWord) add('?', 'mark', 'Question word included');
    else if (sentence.question) add('? eyebrows up', 'mark', 'Question: eyebrows raised');
  });
  for (const word of unknown) add(word, 'unknown', 'No sign in the vocabulary for this word');
  return chips;
}
