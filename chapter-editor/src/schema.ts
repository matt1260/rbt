/**
 * Lossless ProseMirror schema for stored verse HTML (new_testament.nt.rbt).
 *
 * Verse HTML is free-form: colored spans, headings, footnote anchors, tooltip/image
 * blocks, videos. Instead of modelling each construct, the schema is generic:
 *
 *   doc        → one or more editable blocks, lists, or preserved raw blocks.
 *   block      → one top-level text block. attrs.tag is null for a bare run of inline
 *                content (serialised without a wrapper) or e.g. 'h5' / 'div' / 'p'.
 *   raw_block  → any other top-level element (tooltip containers, videos...), kept as
 *                its original outerHTML and not editable.
 *   bullet_list / ordered_list → list containers with editable list_item children.
 *   raw_inline → inline element that can't hold editable text (footnote anchors,
 *                images, empty icons, blocks nested in inline elements).
 *   hard_break → <br>
 *   el (mark)  → any inline formatting element, with its tag and attributes kept
 *                verbatim, so `<span style="color: blue;">` stays byte-identical.
 *                Each parsed element gets a unique `key`, so two adjacent identical
 *                spans (common for centred lines) stay two spans instead of merging.
 *
 * Attributes are always written with setAttribute: ProseMirror's own renderer sets
 * `style` through cssText, which rewrites `#ff00aa` as `rgb(255, 0, 170)`.
 *
 * parseVerse() and serializeDoc() are inverses up to whitespace collapsing, which
 * roundTrips() checks before a verse is allowed into the editor.
 */
import {
  DOMParser as PMDOMParser,
  DOMSerializer,
  Schema,
  type Mark,
  type Node as PMNode,
} from 'prosemirror-model'

export type ElAttrs = Record<string, string>
export interface ElSpec {
  tag: string
  attrs: ElAttrs
}

const BLOCK_TAGS = new Set([
  'address', 'article', 'aside', 'blockquote', 'center', 'details', 'dialog', 'dd', 'div',
  'dl', 'dt', 'fieldset', 'figcaption', 'figure', 'footer', 'form', 'h1', 'h2', 'h3', 'h4',
  'h5', 'h6', 'header', 'hr', 'li', 'main', 'nav', 'ol', 'p', 'pre', 'section', 'table',
  'ul', 'video', 'audio', 'iframe',
])
// Top-level blocks that become editable text blocks when they hold only inline content.
const TEXT_BLOCK_TAGS = new Set(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'div', 'center', 'blockquote'])
const HEADING_TAGS = new Set(['h1', 'h2', 'h3', 'h4', 'h5', 'h6'])

/**
 * A heading with nothing in it: what deleting a heading's text used to store. It has no
 * text to click into, so it's dropped when a verse opens (and so removed on its next save),
 * and a heading emptied in the editor isn't saved. Other empty elements are kept: an empty
 * <div class="sun-icon"> is an icon drawn by CSS.
 */
function isEmptyHeading(el: Element): boolean {
  return HEADING_TAGS.has(el.tagName.toLowerCase()) && !(el.textContent ?? '').trim() && !el.querySelector('*')
}
// Inline formatting elements represented as `el` marks.
const MARK_TAGS = [
  'span', 'b', 'strong', 'i', 'em', 'u', 's', 'strike', 'sub', 'sup', 'font', 'small', 'big',
  'q', 'a', 'mark', 'abbr', 'cite', 'code', 'del', 'ins', 'kbd', 'var', 'bdi', 'bdo', 'dfn', 'time',
]
const MARK_TAG_SET = new Set(MARK_TAGS)

const ATOM_TAG = 'rbt-atom'
const WHITESPACE_RUN = /[ \t\n\r\f]+/g

export function elementAttrs(el: Element): ElAttrs {
  const attrs: ElAttrs = {}
  for (const attr of Array.from(el.attributes)) attrs[attr.name] = attr.value
  return attrs
}

const inertDocs = new WeakMap<Document, Document>()

/**
 * A document with no window, for parsing and serialising verse HTML. Verse HTML holds
 * <video autoplay loop> (and images); parsed into the page's own document, every copy made
 * while checking or serialising a verse became a real off-page video that downloaded and, in
 * Firefox, played and decoded in a loop: edit mode on Genesis 1 kept Firefox at 100% CPU.
 * Elements of a window-less document load and play nothing.
 */
export function inertDocument(doc: Document): Document {
  let inert = inertDocs.get(doc)
  if (!inert) {
    inert = doc.implementation.createHTMLDocument('')
    inertDocs.set(doc, inert)
  }
  return inert
}

function htmlToElement(html: string, doc: Document): Node {
  const tpl = doc.createElement('template')
  tpl.innerHTML = html
  return tpl.content.firstChild ?? doc.createTextNode('')
}

function createElement(tag: string, attrs: ElAttrs, doc: Document): HTMLElement {
  const el = doc.createElement(tag)
  for (const [name, value] of Object.entries(attrs)) el.setAttribute(name, value)
  return el
}

let nextMarkKey = 1
export function newMarkKey(): number {
  return nextMarkKey++
}

export const schema = new Schema({
  nodes: {
    doc: { content: 'block_content+' },
    block: {
      group: 'block_content',
      content: 'inline*',
      attrs: { tag: { default: null }, attrs: { default: {} } },
      parseDOM: [...TEXT_BLOCK_TAGS].map((tag) => ({
        tag,
        getAttrs: (el: HTMLElement) => ({ tag, attrs: elementAttrs(el) }),
      })),
      toDOM: (node) => {
        const el = node.attrs.tag
          ? createElement(node.attrs.tag, node.attrs.attrs, document)
          : createElement('span', { class: 'rbt-run' }, document)
        return { dom: el, contentDOM: el }
      },
    },
    raw_block: {
      group: 'block_content',
      atom: true,
      selectable: false,
      attrs: { html: { default: '' } },
      // Rendered as the element itself so tooltips/images keep their exact layout.
      toDOM: (node) => {
        const el = htmlToElement(node.attrs.html, document)
        if (el instanceof HTMLElement) el.contentEditable = 'false'
        return el as HTMLElement
      },
    },
    bullet_list: {
      group: 'block_content',
      content: 'list_item+',
      attrs: { attrs: { default: {} } },
      parseDOM: [{ tag: 'ul', getAttrs: (el: HTMLElement) => ({ attrs: elementAttrs(el) }) }],
      toDOM: (node) => {
        const el = createElement('ul', node.attrs.attrs, document)
        return { dom: el, contentDOM: el }
      },
    },
    ordered_list: {
      group: 'block_content',
      content: 'list_item+',
      attrs: { attrs: { default: {} } },
      parseDOM: [{ tag: 'ol', getAttrs: (el: HTMLElement) => ({ attrs: elementAttrs(el) }) }],
      toDOM: (node) => {
        const el = createElement('ol', node.attrs.attrs, document)
        return { dom: el, contentDOM: el }
      },
    },
    list_item: {
      content: 'block_content+',
      defining: true,
      attrs: { attrs: { default: {} } },
      parseDOM: [{ tag: 'li', getAttrs: (el: HTMLElement) => ({ attrs: elementAttrs(el) }) }],
      toDOM: (node) => {
        const el = createElement('li', node.attrs.attrs, document)
        return { dom: el, contentDOM: el }
      },
    },
    text: { group: 'inline' },
    hard_break: {
      group: 'inline',
      inline: true,
      selectable: false,
      parseDOM: [{ tag: 'br' }],
      toDOM: () => ['br'],
    },
    raw_inline: {
      group: 'inline',
      inline: true,
      atom: true,
      attrs: { html: { default: '' } },
      parseDOM: [{ tag: ATOM_TAG, getAttrs: (dom) => ({ html: (dom as HTMLElement).getAttribute('data-html') ?? '' }) }],
      toDOM: (node) => {
        const wrap = document.createElement('span')
        wrap.className = 'rbt-raw-inline'
        wrap.contentEditable = 'false'
        wrap.appendChild(htmlToElement(node.attrs.html, document))
        return wrap
      },
    },
  },
  marks: {
    el: {
      attrs: { tag: { default: 'span' }, attrs: { default: {} }, key: { default: 0 } },
      // Several el marks can overlap (a color span inside a greek-header span).
      excludes: '',
      parseDOM: [{
        tag: MARK_TAGS.join(','),
        getAttrs: (el: HTMLElement) => ({ tag: el.tagName.toLowerCase(), attrs: elementAttrs(el), key: newMarkKey() }),
      }],
      toDOM: (mark) => {
        const el = createElement(mark.attrs.tag, mark.attrs.attrs, document)
        return { dom: el, contentDOM: el }
      },
    },
  },
})

// ---------------------------------------------------------------------------
// Parsing

function isFootnoteAnchor(el: Element): boolean {
  return el.tagName === 'A' && (el.classList.contains('sdfootnoteanc') || (el.getAttribute('href') ?? '').includes('footnote='))
}

/**
 * Whether el holds a block element the editor would have to edit through. A block inside a
 * non-mark element (an image cue's <button> holding a <video>) doesn't count: prepareInline
 * keeps that element whole as an atom, block and all.
 */
function hasBlockDescendant(el: Element): boolean {
  return Array.from(el.querySelectorAll('*')).some((child) => {
    if (!BLOCK_TAGS.has(child.tagName.toLowerCase())) return false
    for (let up = child.parentElement; up && up !== el; up = up.parentElement) {
      if (!MARK_TAG_SET.has(up.tagName.toLowerCase())) return false
    }
    return true
  })
}

function makeAtom(el: Element, doc: Document): Element {
  const atom = doc.createElement(ATOM_TAG)
  atom.setAttribute('data-html', el.outerHTML)
  return atom
}

/**
 * Prepare inline content for the ProseMirror parser: collapse whitespace runs (as the
 * browser does when rendering) and swap anything that can't be an editable mark for an
 * atom placeholder.
 */
function prepareInline(node: Node, doc: Document): Node | null {
  if (node.nodeType === 3) {
    return doc.createTextNode((node.nodeValue ?? '').replace(WHITESPACE_RUN, ' '))
  }
  if (node.nodeType !== 1) return null // comments etc.
  const el = node as Element
  const tag = el.tagName.toLowerCase()
  if (tag === 'br') return el.cloneNode(false)
  if (!MARK_TAG_SET.has(tag) || isFootnoteAnchor(el) || !(el.textContent ?? '').trim() || hasBlockDescendant(el)) {
    return makeAtom(el, doc)
  }
  const copy = el.cloneNode(false) as Element
  for (const child of Array.from(el.childNodes)) {
    const prepared = prepareInline(child, doc)
    if (prepared) copy.appendChild(prepared)
  }
  return copy
}

function prepareListElement(list: Element, doc: Document): Element {
  const preparedList = list.cloneNode(false) as Element
  for (const item of Array.from(list.children)) {
    if (item.tagName.toLowerCase() !== 'li') {
      preparedList.appendChild(item.cloneNode(true))
      continue
    }
    const preparedItem = item.cloneNode(false) as Element
    for (const child of Array.from(item.childNodes)) {
      if (child.nodeType === 1) {
        const element = child as Element
        const tag = element.tagName.toLowerCase()
        if (tag === 'ul' || tag === 'ol') {
          preparedItem.appendChild(prepareListElement(element, doc))
          continue
        }
        if (TEXT_BLOCK_TAGS.has(tag) && !hasBlockDescendant(element)) {
          const preparedBlock = element.cloneNode(false) as Element
          for (const inline of Array.from(element.childNodes)) {
            const prepared = prepareInline(inline, doc)
            if (prepared) preparedBlock.appendChild(prepared)
          }
          preparedItem.appendChild(preparedBlock)
          continue
        }
      }
      const prepared = prepareInline(child, doc)
      if (prepared) preparedItem.appendChild(prepared)
    }
    preparedList.appendChild(preparedItem)
  }
  return preparedList
}

export function parseVerse(html: string, doc: Document): PMNode {
  doc = inertDocument(doc)
  const container = doc.createElement('div')
  container.innerHTML = html
  const parser = PMDOMParser.fromSchema(schema)
  const blocks: PMNode[] = []
  let run: Node[] = []

  const parseInto = (nodes: Node[], tag: string | null, attrs: ElAttrs) => {
    const holder = doc.createElement('div')
    for (const child of nodes) {
      const prepared = prepareInline(child, doc)
      if (prepared) holder.appendChild(prepared)
    }
    blocks.push(parser.parse(holder, {
      topNode: schema.nodes.block.create({ tag, attrs }),
      preserveWhitespace: 'full',
    }))
  }
  const flushRun = () => {
    if (run.length) parseInto(run, null, {})
    run = []
  }

  for (const child of Array.from(container.childNodes)) {
    const tag = child.nodeType === 1 ? (child as Element).tagName.toLowerCase() : ''
    if (!BLOCK_TAGS.has(tag)) {
      run.push(child)
      continue
    }
    flushRun()
    const el = child as Element
    if (isEmptyHeading(el)) continue
    if (TEXT_BLOCK_TAGS.has(tag) && !hasBlockDescendant(el) && (el.textContent ?? '').trim()) {
      parseInto(Array.from(el.childNodes), tag, elementAttrs(el))
    } else if ((tag === 'ul' || tag === 'ol') && el.querySelector('li')) {
      const type = tag === 'ul' ? schema.nodes.bullet_list : schema.nodes.ordered_list
      blocks.push(parser.parse(prepareListElement(el, doc), {
        topNode: type.create({ attrs: elementAttrs(el) }),
        preserveWhitespace: 'full',
      }))
    } else {
      blocks.push(schema.nodes.raw_block.create({ html: el.outerHTML }))
    }
  }
  flushRun()
  if (!blocks.length) blocks.push(schema.nodes.block.create({ tag: null, attrs: {} }))
  return schema.nodes.doc.create(null, blocks)
}

// ---------------------------------------------------------------------------
// Serialising

function inlineSerializer(doc: Document): DOMSerializer {
  return new DOMSerializer(
    {
      block: (node) => {
        const el = node.attrs.tag
          ? createElement(node.attrs.tag, node.attrs.attrs, doc)
          : createElement('span', { class: 'rbt-run' }, doc)
        return { dom: el, contentDOM: el }
      },
      // DOMOutputSpec accepts any DOM node; its type only admits elements.
      text: (node) => doc.createTextNode(node.text ?? '') as unknown as HTMLElement,
      hard_break: () => doc.createElement('br'),
      raw_inline: (node) => htmlToElement(node.attrs.html, doc) as HTMLElement,
      bullet_list: (node) => {
        const el = createElement('ul', node.attrs.attrs, doc)
        return { dom: el, contentDOM: el }
      },
      ordered_list: (node) => {
        const el = createElement('ol', node.attrs.attrs, doc)
        return { dom: el, contentDOM: el }
      },
      list_item: (node) => {
        const el = createElement('li', node.attrs.attrs, doc)
        return { dom: el, contentDOM: el }
      },
    },
    {
      el: (mark: Mark) => {
        const el = createElement(mark.attrs.tag, mark.attrs.attrs, doc)
        return { dom: el, contentDOM: el }
      },
    },
  )
}

function serializeList(node: PMNode, doc: Document, serializer: DOMSerializer): HTMLElement {
  const list = createElement(node.type === schema.nodes.bullet_list ? 'ul' : 'ol', node.attrs.attrs, doc)
  node.forEach((item) => {
    const li = createElement('li', item.attrs.attrs, doc)
    item.forEach((child) => {
      if (child.type === schema.nodes.bullet_list || child.type === schema.nodes.ordered_list) {
        li.appendChild(serializeList(child, doc, serializer))
      } else if (child.type === schema.nodes.raw_block) {
        li.appendChild(htmlToElement(child.attrs.html, doc))
      } else {
        const inline = serializer.serializeFragment(child.content, { document: doc })
        if (child.attrs.tag) {
          const block = createElement(child.attrs.tag, child.attrs.attrs, doc)
          block.appendChild(inline)
          li.appendChild(block)
        } else {
          li.appendChild(inline)
        }
      }
    })
    list.appendChild(li)
  })
  return list
}

export function serializeDoc(pmDoc: PMNode, doc: Document): string {
  doc = inertDocument(doc)
  const out = doc.createElement('div')
  const serializer = inlineSerializer(doc)
  pmDoc.forEach((block) => {
    if (block.type === schema.nodes.raw_block) {
      out.appendChild(htmlToElement(block.attrs.html, doc))
      return
    }
    if (block.type === schema.nodes.bullet_list || block.type === schema.nodes.ordered_list) {
      out.appendChild(serializeList(block, doc, serializer))
      return
    }
    if (HEADING_TAGS.has(block.attrs.tag) && !block.textContent.trim() &&
      !block.content.content.some((node) => node.type === schema.nodes.raw_inline)) return
    const inline = serializer.serializeFragment(block.content, { document: doc })
    if (block.attrs.tag) {
      const el = createElement(block.attrs.tag, block.attrs.attrs, doc)
      el.appendChild(inline)
      out.appendChild(el)
    } else {
      out.appendChild(inline)
    }
  })
  return out.innerHTML
}

// ---------------------------------------------------------------------------
// What the chapter page does to its text (static/chapter-viewer.js)

const COLOR_ONLY = /^\s*color\s*:[^;]*;?\s*$/i

/**
 * HTML read from the page, as it is stored. Undoes the Blue/Magenta toggles: they rewrite color
 * spans to `color: rgb(255, 0, 170)`, or `color: inherit` with the original in
 * data-orig-color-*, and the paraphrase sanitiser keeps only the canonical `color: blue;` /
 * `color: #ff00aa;` spans. And takes out the spans the Names button works with: .name-q round
 * an original name's brackets, .name-loose round brackets that aren't tagged as a pair.
 */
export function restorePageHtml(html: string, doc: Document): string {
  const tpl = doc.createElement('template')
  tpl.innerHTML = html
  for (const added of Array.from(tpl.content.querySelectorAll('.name-q, .name-loose'))) added.replaceWith(...Array.from(added.childNodes))
  tpl.content.normalize()
  for (const span of Array.from(tpl.content.querySelectorAll<HTMLElement>('span[style]'))) {
    const magenta = span.hasAttribute('data-orig-color-magenta')
    const blue = span.hasAttribute('data-orig-color-blue')
    span.removeAttribute('data-orig-color-magenta')
    span.removeAttribute('data-orig-color-blue')
    if (!COLOR_ONLY.test(span.getAttribute('style') ?? '')) continue
    const color = span.style.color
    if (magenta || color === 'rgb(255, 0, 170)') span.setAttribute('style', 'color: #ff00aa;')
    else if (blue || color === 'rgb(0, 0, 255)') span.setAttribute('style', 'color: blue;')
  }
  return tpl.innerHTML
}

// ---------------------------------------------------------------------------
// Round-trip guard

/** Canonical form for comparing verse HTML: browser-serialised, whitespace runs collapsed. */
export function normalizeHtml(html: string, doc: Document): string {
  doc = inertDocument(doc)
  const container = doc.createElement('div')
  container.innerHTML = html
  const walker = doc.createTreeWalker(container, 4 /* NodeFilter.SHOW_TEXT */)
  const texts: Text[] = []
  while (walker.nextNode()) texts.push(walker.currentNode as Text)
  for (const text of texts) {
    const original = text.nodeValue ?? ''
    if (!original.trim() && ['ul', 'ol'].includes(text.parentElement?.tagName.toLowerCase() ?? '')) {
      text.remove()
      continue
    }
    const value = original.replace(WHITESPACE_RUN, ' ')
    if (value) text.nodeValue = value
    else text.remove()
  }
  return container.innerHTML
}

/**
 * True when the editor would store this verse back unchanged (modulo whitespace), apart
 * from dropping empty headings (isEmptyHeading).
 */
export function roundTrips(html: string, doc: Document): boolean {
  doc = inertDocument(doc)
  try {
    const container = doc.createElement('div')
    container.innerHTML = html
    for (const el of Array.from(container.children)) if (isEmptyHeading(el)) el.remove()
    return normalizeHtml(serializeDoc(parseVerse(html, doc), doc), doc) === normalizeHtml(container.innerHTML, doc)
  } catch {
    return false
  }
}

export function sameHtml(a: string, b: string, doc: Document): boolean {
  return a === b || normalizeHtml(a, doc) === normalizeHtml(b, doc)
}
