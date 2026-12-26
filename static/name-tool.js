/*
 * The Name tool of the verse edit pages (nt-verse-editor.js, ot-editor.js): tags the selected
 * words and their original as one pair, as search/name_tags.py writes them:
 *
 *   <span class="rbt-name" style="color: blue;"><span class="name-rbt">Small One</span><span class="name-orig"> ("Paul")</span></span>
 *
 * The reader's Names button shows one half or the other. The chapter pages' inline editor has
 * the same form in chapter-editor/src (commands.ts, ui/Toolbar.tsx).
 *
 *   RBTNames.open({ editor, range, anchor, toast, onChange })
 */
(function () {
  'use strict';

  const COLOURS = { m: 'color: blue;', f: 'color: #ff00aa;', '': '' };
  const BRACKETED = /^\s*[(（]\s*["“”„«»‹›'‘’]+([^()（）]*?)["“”„«»‹›'‘’]+\s*[)）]/;
  let form = null;

  const elementOf = (node) => (node.nodeType === 1 ? node : node.parentElement);

  function genderOf(el) {
    const style = (el && el.getAttribute('style')) || '';
    if (/blue|#00f\b|#0000ff|rgb\(0, ?0, ?255\)/i.test(style)) return 'm';
    return /#ff00aa|rgb\(255, ?0, ?170\)/i.test(style) ? 'f' : '';
  }

  /** <span style="color: …"> and nothing else. */
  function isColourSpan(el) {
    return !!el && el.nodeType === 1 && el.tagName === 'SPAN' && el.attributes.length === 1 && /^\s*color\s*:[^;]*;?\s*$/i.test(el.getAttribute('style') || '');
  }

  function originalOf(pair) {
    const text = (pair.querySelector('.name-orig') || { textContent: '' }).textContent;
    const m = BRACKETED.exec(text);
    return (m ? m[1] : text).trim();
  }

  /** Text positions of the block the range is in, to look at the words around it. */
  function textFrom(editor, node, offset) {
    const range = document.createRange();
    range.setStart(node, offset);
    range.setEnd(editor, editor.childNodes.length);
    return range;
  }

  /** The end of `count` characters after (node, offset). */
  function advance(editor, node, offset, count) {
    const walker = document.createTreeWalker(editor, NodeFilter.SHOW_TEXT);
    const from = textFrom(editor, node, offset);
    while (walker.nextNode()) {
      const text = walker.currentNode;
      if (!from.intersectsNode(text)) continue;
      const start = text === from.startContainer ? from.startOffset : 0;
      if (text !== from.startContainer && from.comparePoint(text, 0) < 0) continue;
      if (text.length - start >= count) return { node: text, offset: start + count };
      count -= text.length - start;
    }
    return null;
  }

  function wordAt(range) {
    const node = range.startContainer;
    if (node.nodeType !== 3) return null;
    const letter = /[\p{L}\p{M}\p{N}'’-]/u;
    let a = range.startOffset, b = a;
    while (a > 0 && letter.test(node.data[a - 1])) a--;
    while (b < node.length && letter.test(node.data[b])) b++;
    if (a === b) return null;
    const word = document.createRange();
    word.setStart(node, a); word.setEnd(node, b);
    return word;
  }

  /** What the tool works on: the pair the caret is in, or the selected words (or the caret's word). */
  function target(editor, range) {
    const pair = elementOf(range.commonAncestorContainer).closest('.rbt-name');
    if (pair && editor.contains(pair)) {
      const half = pair.querySelector('.name-rbt');
      return { pair, rendering: (half || pair).textContent, original: originalOf(pair), gender: genderOf(pair) };
    }
    const words = range.collapsed ? wordAt(range) : range.cloneRange();
    if (!words || !words.toString().trim()) return null;
    const touched = Array.from(editor.querySelectorAll('.rbt-name')).find((el) => words.intersectsNode(el));
    if (touched) return target(editor, (() => { const r = document.createRange(); r.selectNodeContents(touched); return r; })());
    // Leave spaces at the ends out of the name.
    const text = words.toString();
    const lead = text.length - text.trimStart().length;
    const start = lead ? advance(editor, words.startContainer, words.startOffset, lead) : null;
    if (start) words.setStart(start.node, start.offset);
    const end = advance(editor, words.startContainer, words.startOffset, text.trim().length);
    if (end) words.setEnd(end.node, end.offset);
    const after = BRACKETED.exec(textFrom(editor, words.endContainer, words.endOffset).toString());
    const inside = Array.from((words.cloneContents()).querySelectorAll('span')).find(isColourSpan);
    const around = elementOf(words.commonAncestorContainer).closest('span[style]');
    return {
      pair: null, range: words, bracket: after ? after[0].length : 0, rendering: text.trim(),
      original: after ? after[1].trim() : '', gender: genderOf(inside) || (isColourSpan(around) ? genderOf(around) : ''),
    };
  }

  /** The same name tagged elsewhere in these texts fills in the original and the gender. */
  function fillFromTwin(t) {
    if (t.original) return t;
    const bare = (s) => s.trim().replace(/^the\s+/i, '').toLowerCase();
    const twin = Array.from(document.querySelectorAll('.rbt-name'))
      .find((el) => el.querySelector('.name-rbt') && bare(el.querySelector('.name-rbt').textContent) === bare(t.rendering));
    if (twin) { t.original = originalOf(twin); t.gender = t.gender || genderOf(twin); }
    return t;
  }

  function span(className) {
    const el = document.createElement('span');
    el.className = className;
    return el;
  }

  function apply(editor, t, rendering, original, gender) {
    if (t.pair) {
      let half = t.pair.querySelector('.name-rbt');
      let orig = t.pair.querySelector('.name-orig');
      if (!half) { half = span('name-rbt'); t.pair.prepend(half); }
      if (!orig) { orig = span('name-orig'); t.pair.append(orig); }
      if (half.textContent !== rendering) half.textContent = rendering;
      orig.textContent = ` ("${original}")`;
      if (gender) t.pair.setAttribute('style', COLOURS[gender]); else t.pair.removeAttribute('style');
      return t.pair;
    }
    if (t.bracket) {                                        // an untagged ("Paul") after the words
      const end = advance(editor, t.range.endContainer, t.range.endOffset, t.bracket);
      const gone = document.createRange();
      gone.setStart(t.range.endContainer, t.range.endOffset);
      gone.setEnd(end.node, end.offset);
      const at = t.range.cloneRange();
      gone.deleteContents();
      t.range = at;
    }
    const pair = span('rbt-name');
    if (gender) pair.setAttribute('style', COLOURS[gender]);
    const half = span('name-rbt');
    const words = t.range.extractContents();
    if (words.textContent === rendering) {
      half.append(words);
      half.querySelectorAll('span').forEach((el) => { if (isColourSpan(el)) el.replaceWith(...el.childNodes); });
    } else {
      half.textContent = rendering;
    }
    const orig = span('name-orig');
    orig.textContent = ` ("${original}")`;
    pair.append(half, orig);
    t.range.insertNode(pair);
    // The words were the whole of a colour span: the pair takes its place. Empty leftovers go.
    const parent = pair.parentElement;
    if (isColourSpan(parent) && parent !== editor && parent.textContent === pair.textContent) parent.replaceWith(pair);
    [pair.previousSibling, pair.nextSibling].forEach((n) => { if (n && isColourSpan(n) && !n.textContent) n.remove(); });
    return pair;
  }

  /** Untag: the translated name stays, in its colour. */
  function untag(pair) {
    const half = pair.querySelector('.name-rbt') || pair;
    const words = Array.from(half.childNodes);
    const colour = genderOf(pair);
    if (!colour) { pair.replaceWith(...words); return; }
    const el = document.createElement('span');
    el.setAttribute('style', COLOURS[colour]);
    el.append(...words);
    pair.replaceWith(el);
  }

  function close() { if (form) { form.remove(); form = null; } }

  function open({ editor, range, anchor, toast, onChange }) {
    if (form) { close(); return; }
    const found = range && target(editor, range);
    if (!found) { toast('Select the translated name first (or click into it).', true); return; }
    const t = fillFromTwin(found);
    form = document.createElement('form');
    form.className = 'name-tool';
    form.innerHTML = `
      <label>Translated <input name="rendering" autocomplete="off"></label>
      <label>Original <input name="original" autocomplete="off" placeholder="Paul"></label>
      <div class="name-tool__genders" role="radiogroup" aria-label="Gender">
        <label class="is-m"><input type="radio" name="gender" value="m"> Masculine</label>
        <label class="is-f"><input type="radio" name="gender" value="f"> Feminine</label>
        <label><input type="radio" name="gender" value=""> No color</label>
      </div>
      <div class="name-tool__actions">
        ${t.pair ? '<button type="button" data-act="untag">Untag</button>' : ''}
        <button type="submit" class="is-primary">${t.pair ? 'Update' : 'Tag name'}</button>
      </div>`;
    form.elements.rendering.value = t.rendering.trim();
    form.elements.original.value = t.original;
    form.querySelector(`input[name="gender"][value="${t.gender}"]`).checked = true;
    document.body.append(form);
    const box = anchor.getBoundingClientRect();
    form.style.left = `${Math.max(8, Math.min(box.left, window.innerWidth - form.offsetWidth - 8))}px`;
    form.style.top = `${Math.min(box.bottom + 6, window.innerHeight - form.offsetHeight - 8)}px`;
    form.elements.original.focus();
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const rendering = form.elements.rendering.value.trim();
      const original = form.elements.original.value.trim();
      if (!rendering || !original) { toast('A name needs both its translation and its original.', true); return; }
      const pair = apply(editor, t, rendering, original, form.elements.gender.value);
      close();
      const after = document.createRange();
      after.setStartAfter(pair); after.collapse(true);
      editor.focus();
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(after);
      onChange();
    });
    const off = form.querySelector('[data-act="untag"]');
    if (off) off.addEventListener('click', () => { untag(t.pair); close(); onChange(); });
  }

  document.addEventListener('keydown', (e) => { if (form && e.key === 'Escape') { e.stopPropagation(); close(); } }, true);
  document.addEventListener('mousedown', (e) => {
    if (form && !form.contains(e.target) && !e.target.closest('[data-cmd="name"]')) close();
  });

  /** For "remove formatting": untag the name the caret is in. False when it is in none. */
  function untagAt(editor, range) {
    const pair = range && elementOf(range.commonAncestorContainer).closest('.rbt-name');
    if (!pair || !editor.contains(pair)) return false;
    untag(pair);
    return true;
  }

  window.RBTNames = { open, untagAt };
})();
