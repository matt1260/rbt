/**
 * Formatting tools for the floating toolbar. They mirror the buttons on the verse edit
 * page (translate/templates/edit_nt_verse.html) and produce the same markup.
 *
 * With an empty selection a tool applies to the word under the caret.
 */
import { Fragment, type Mark, type MarkType, type Node as PMNode } from 'prosemirror-model'
import { liftListItem, wrapInList } from 'prosemirror-schema-list'
import { EditorState, TextSelection, type Transaction } from 'prosemirror-state'
import type { EditorView } from 'prosemirror-view'
import { newMarkKey, schema, type ElAttrs, type ElSpec } from './schema'

export type Tool =
  | { kind: 'mark'; id: string; label: string; title: string; spec: ElSpec; aliases?: ElSpec[] }
  | { kind: 'color'; id: string; label: string; title: string; spec: ElSpec | null }
  | { kind: 'block'; id: string; label: string; title: string; spec: ElSpec }
  | { kind: 'list'; id: string; label: string; title: string; node: 'bullet_list' | 'ordered_list' }

const span = (attrs: ElAttrs): ElSpec => ({ tag: 'span', attrs })

export const TOOLS: Tool[] = [
  { kind: 'color', id: 'pink', label: '', title: 'Pink text', spec: span({ style: 'color: #ff00aa;' }) },
  { kind: 'color', id: 'blue', label: '', title: 'Blue text', spec: span({ style: 'color: blue;' }) },
  { kind: 'color', id: 'nocolor', label: '⌀', title: 'Remove color', spec: null },
  { kind: 'mark', id: 'bold', label: 'B', title: 'Bold (⌘B)', spec: { tag: 'strong', attrs: {} }, aliases: [{ tag: 'b', attrs: {} }] },
  { kind: 'mark', id: 'italic', label: 'I', title: 'Italic (⌘I)', spec: { tag: 'em', attrs: {} }, aliases: [{ tag: 'i', attrs: {} }] },
  { kind: 'mark', id: 'hayah', label: 'היה', title: 'Hayah', spec: span({ class: 'hayah' }) },
  { kind: 'block', id: 'h5', label: 'h5', title: 'Heading', spec: { tag: 'h5', attrs: {} } },
  { kind: 'list', id: 'bullet-list', label: '•', title: 'Bulleted list', node: 'bullet_list' },
  { kind: 'list', id: 'ordered-list', label: '1.', title: 'Numbered list', node: 'ordered_list' },
  // Paraphrase paragraphs only (toggleParagraphQuote).
  { kind: 'block', id: 'quote', label: '❝', title: 'Quote: the selected text, or the whole paragraph', spec: { tag: 'blockquote', attrs: { class: 'pp-poetry' } } },
  { kind: 'mark', id: 'hebrew-header', label: 'א', title: 'Hebrew header', spec: span({ class: 'hebrew-header' }) },
  { kind: 'mark', id: 'greek-header', label: 'Ω', title: 'Greek header', spec: span({ class: 'greek-header' }) },
  { kind: 'mark', id: 'center', label: '≡', title: 'Center line', spec: span({ style: 'display: block; text-align: center;' }) },
  { kind: 'mark', id: 'last-center', label: '≡ₗ', title: 'Center last line', spec: span({ class: 'last_center' }) },
  // Verses only (applyIndent, removeIndent).
  { kind: 'mark', id: 'indent', label: '⇥', title: 'Poetry indent: the selected text, or from the caret to the end of the verse', spec: span({ class: 'poetry-indent' }) },
  { kind: 'mark', id: 'outdent', label: '⇤', title: 'Remove the poetry indent the caret is in', spec: span({ class: 'poetry-indent' }) },
  { kind: 'block', id: 'sun', label: '☀', title: 'Sun', spec: { tag: 'div', attrs: { class: 'sun-icon' } } },
  // Outside verses (paraphrase paragraphs, notes, footnotes) the sun wraps the words inline.
  { kind: 'mark', id: 'sun-inline', label: '☀', title: 'Sun', spec: span({ class: 'sun-icon' }) },
]

function sameAttrs(a: ElAttrs, b: ElAttrs): boolean {
  const keys = Object.keys(a)
  return keys.length === Object.keys(b).length && keys.every((k) => a[k] === b[k])
}

function matches(mark: Mark, spec: ElSpec): boolean {
  return mark.type === schema.marks.el && mark.attrs.tag === spec.tag && sameAttrs(mark.attrs.attrs, spec.attrs)
}

/** A plain color span: `<span style="color: …;">` with no other attributes or declarations. */
function isColor(mark: Mark): boolean {
  if (mark.type !== schema.marks.el || mark.attrs.tag !== 'span') return false
  const attrs = mark.attrs.attrs as ElAttrs
  const keys = Object.keys(attrs)
  return keys.length === 1 && keys[0] === 'style' && /^\s*color\s*:[^;]*;?\s*$/i.test(attrs.style)
}

function createMark(spec: ElSpec): Mark {
  return (schema.marks.el as MarkType).create({ tag: spec.tag, attrs: spec.attrs, key: newMarkKey() })
}

const WORD_CHAR = /[\p{L}\p{M}\p{N}'’\-]/u

/** The selection, or the word around an empty caret. Null if there's nothing to format. */
export function targetRange(state: EditorState): { from: number; to: number } | null {
  const { from, to, empty, $from } = state.selection
  if (!empty) return { from, to }
  const parent = $from.parent
  if (!parent.isTextblock) return null
  const start = $from.start()
  const text = parent.textBetween(0, parent.content.size, undefined, '￼')
  let left = $from.parentOffset
  let right = $from.parentOffset
  while (left > 0 && WORD_CHAR.test(text[left - 1])) left--
  while (right < text.length && WORD_CHAR.test(text[right])) right++
  return left === right ? null : { from: start + left, to: start + right }
}

function marksInRange(state: EditorState, from: number, to: number, keep: (mark: Mark) => boolean): Mark[] {
  const found: Mark[] = []
  state.doc.nodesBetween(from, to, (node) => {
    for (const mark of node.marks) if (keep(mark) && !found.includes(mark)) found.push(mark)
  })
  return found
}

/** True when every text character in the range carries a mark matching one of the specs. */
function rangeHasMark(state: EditorState, from: number, to: number, specs: ElSpec[]): boolean {
  let sawText = false
  let all = true
  state.doc.nodesBetween(from, to, (node) => {
    if (!node.isText) return
    sawText = true
    if (!node.marks.some((mark) => specs.some((spec) => matches(mark, spec)))) all = false
  })
  return sawText && all
}

function currentBlock(state: EditorState) {
  const { $from } = state.selection
  return { node: $from.parent, pos: $from.before() }
}

export function isToolActive(state: EditorState, tool: Tool): boolean {
  if (tool.id === 'quote') return currentBlock(state).node.attrs.tag === 'blockquote'
  if (tool.id === 'indent') return indentMarksAt(state).length > 0
  if (tool.id === 'outdent') return false
  if (tool.kind === 'list') {
    for (let depth = state.selection.$from.depth; depth > 0; depth--) {
      const type = state.selection.$from.node(depth).type
      if (type === schema.nodes.bullet_list || type === schema.nodes.ordered_list) return type === schema.nodes[tool.node]
    }
    return false
  }
  if (tool.kind === 'block') {
    const { node } = currentBlock(state)
    return node.attrs.tag === tool.spec.tag && sameAttrs(node.attrs.attrs ?? {}, tool.spec.attrs)
  }
  if (!tool.spec) return false
  const range = targetRange(state)
  if (!range) {
    const marks = state.storedMarks ?? state.selection.$from.marks()
    return marks.some((mark) => matches(mark, tool.spec!))
  }
  return rangeHasMark(state, range.from, range.to, [tool.spec, ...(tool.kind === 'mark' ? tool.aliases ?? [] : [])])
}

const INDENT: ElSpec = span({ class: 'poetry-indent' })

/**
 * The poetry-indent spans the selection touches; with a caret, the one it sits in or
 * against (at either edge). Each span is its own mark (marks carry a unique key).
 */
export function indentMarksAt(state: EditorState): Mark[] {
  const { from, to, empty, $from } = state.selection
  const found: Mark[] = []
  const add = (marks: readonly Mark[]) => {
    for (const mark of marks) if (matches(mark, INDENT) && !found.some((m) => m.eq(mark))) found.push(mark)
  }
  if (empty) {
    add($from.nodeBefore?.marks ?? [])
    add($from.nodeAfter?.marks ?? [])
  } else {
    state.doc.nodesBetween(from, to, (node) => { add(node.marks) })
  }
  return found
}

/** Where one mark (one span) starts and ends in the doc. */
function markExtent(doc: PMNode, mark: Mark): { from: number; to: number } | null {
  let start = -1
  let end = -1
  doc.descendants((node, pos) => {
    if (!node.isInline || !mark.isInSet(node.marks)) return
    if (start < 0) start = pos
    end = pos + node.nodeSize
  })
  return start < 0 ? null : { from: start, to: end }
}

/**
 * Indent: the selected text, or with a caret everything from the caret (or the word it is
 * in) to the end of the block, becomes a poetry indent. Inside an indent it does nothing
 * (Remove indent takes it out).
 */
export function applyIndent(state: EditorState): Transaction | null {
  if (indentMarksAt(state).length) return null
  const { $from, $to, empty } = state.selection
  if ($from.parent !== $to.parent || !$from.parent.isTextblock) return null
  let from = state.selection.from
  let to = state.selection.to
  if (empty) {
    from = targetRange(state)?.from ?? from
    to = $from.end()
  }
  // Leave out spaces and line breaks at the ends: the indent starts its own line.
  const text = state.doc.textBetween(from, to, '\n', '\n')
  from += text.length - text.replace(/^\s+/u, '').length
  to -= text.length - text.replace(/\s+$/u, '').length
  if (from >= to) return null
  // The indent goes outside the words' own styling, so it is saved as one span around them
  // (addMark would put it innermost: a block-level span inside every colored word).
  const start = $from.start()
  const indent = createMark(INDENT)
  const parts: PMNode[] = []
  $from.parent.content.cut(from - start, to - start).forEach((node) => { parts.push(node.mark([indent, ...node.marks])) })
  const tr = state.tr.replaceWith(from, to, Fragment.fromArray(parts))
  return tr.setSelection(TextSelection.create(tr.doc, state.selection.from, state.selection.to)).scrollIntoView()
}

/** Remove indent: takes out every poetry-indent span the selection or caret touches, whole. */
export function removeIndent(state: EditorState): Transaction | null {
  const marks = indentMarksAt(state)
  if (!marks.length) return null
  const tr = state.tr
  for (const mark of marks) {
    const extent = markExtent(state.doc, mark)
    if (extent) tr.removeMark(extent.from, extent.to, mark)
  }
  return tr.scrollIntoView()
}

/** Build the transaction for a toolbar click, or null when the tool can't apply here. */
export function applyTool(state: EditorState, tool: Tool): Transaction | null {
  if (tool.id === 'indent') return applyIndent(state)
  if (tool.id === 'outdent') return removeIndent(state)
  if (tool.kind === 'block') return toggleBlock(state, tool.spec)
  if (tool.kind === 'list') return toggleList(state, tool.node)
  const range = targetRange(state)
  if (!range) return null
  const { from, to } = range
  const tr = state.tr

  if (tool.kind === 'color') {
    // On a tagged name the color is the pair's own (its gender), not a span inside it.
    const pair = nameMarkAt(state)
    if (pair) return recolorName(state, pair, tool.spec)
    for (const mark of marksInRange(state, from, to, isColor)) tr.removeMark(from, to, mark)
    if (tool.spec) tr.addMark(from, to, createMark(tool.spec))
  } else {
    const specs = [tool.spec, ...(tool.aliases ?? [])]
    if (rangeHasMark(state, from, to, specs)) {
      for (const mark of marksInRange(state, from, to, (m) => specs.some((s) => matches(m, s)))) tr.removeMark(from, to, mark)
    } else {
      tr.addMark(from, to, createMark(tool.spec))
    }
  }
  // Keep the caret where it was; a word-expanded range shouldn't turn into a selection.
  return tr.setSelection(TextSelection.create(tr.doc, state.selection.from, state.selection.to)).scrollIntoView()
}

function toggleList(state: EditorState, nodeName: 'bullet_list' | 'ordered_list'): Transaction | null {
  const listType = schema.nodes[nodeName]
  const itemType = schema.nodes.list_item
  const { $from } = state.selection
  for (let depth = $from.depth; depth > 0; depth--) {
    const node = $from.node(depth)
    if (node.type !== schema.nodes.bullet_list && node.type !== schema.nodes.ordered_list) continue
    const pos = $from.before(depth)
    if (node.type === listType) {
      let transaction: Transaction | null = null
      liftListItem(itemType)(state, (tr) => { transaction = tr })
      return transaction
    }
    return state.tr.setNodeMarkup(pos, listType, node.attrs).scrollIntoView()
  }
  let transaction: Transaction | null = null
  wrapInList(listType)(state, (tr) => { transaction = tr })
  return transaction
}

/**
 * Wrap the target range in its own block (e.g. <h5>), splitting the surrounding text
 * block around it. Applied inside a block that already has that tag, it unwraps.
 */
function toggleBlock(state: EditorState, spec: ElSpec): Transaction | null {
  const { node, pos } = currentBlock(state)
  const tr = state.tr
  if (node.attrs.tag === spec.tag && sameAttrs(node.attrs.attrs ?? {}, spec.attrs)) {
    return tr.setNodeMarkup(pos, undefined, { tag: null, attrs: {} })
  }
  const range = targetRange(state)
  if (!range) return null
  const $from = state.doc.resolve(range.from)
  const $to = state.doc.resolve(range.to)
  if ($from.parent !== $to.parent) return null

  if (range.to < $to.end()) tr.split(range.to)
  if (range.from > $from.start()) tr.split(range.from)
  const $inner = tr.doc.resolve(tr.mapping.map(range.from, 1))
  tr.setNodeMarkup($inner.before(), undefined, { tag: spec.tag, attrs: spec.attrs })
  return tr.scrollIntoView()
}

const HEADING_PLACEHOLDER = 'Heading'

/** Size of the atoms (verse anchors) a block opens with, before its first text. */
function leadingAtomsSize(block: PMNode): number {
  let size = 0
  for (let i = 0; i < block.childCount && block.child(i).type === schema.nodes.raw_inline; i++) size += block.child(i).nodeSize
  return size
}

/**
 * The h5 tool in a paraphrase paragraph, which can have one heading: the line above it
 * (the editor's first block). In the heading it turns it back into the paragraph's opening
 * text; on text at the very start of the paragraph it lifts that text into the heading;
 * anywhere else it adds a heading with its placeholder text selected, ready to type over
 * (or moves to the existing one).
 */
export function toggleParagraphHeading(state: EditorState, spec: ElSpec): Transaction {
  const first = state.doc.firstChild!
  const hasHeading = first.type === schema.nodes.block && first.attrs.tag === spec.tag
  const inFirst = state.selection.$from.index(0) === 0
  if (hasHeading && inFirst) {
    if (state.doc.childCount === 1) return state.tr.setNodeMarkup(0, undefined, { tag: 'p', attrs: {} })
    const tr = state.tr.delete(0, first.nodeSize)
    const at = 1 + leadingAtomsSize(tr.doc.firstChild!)
    tr.insert(at, first.content.append(Fragment.from(schema.text(' '))))
    return tr.setSelection(TextSelection.create(tr.doc, at + first.content.size)).scrollIntoView()
  }
  if (hasHeading) return state.tr.setSelection(TextSelection.create(state.doc, first.nodeSize - 1)).scrollIntoView()

  const range = targetRange(state)
  if (range && inFirst && range.from <= 1 + leadingAtomsSize(first) && state.doc.resolve(range.to).index(0) === 0) {
    const lifted = first.content.cut(range.from - 1, range.to - 1)
    const tr = state.tr.delete(range.from, range.to)
    // Drop the space the lifted words leave at the start of the paragraph.
    const next = tr.doc.resolve(range.from).nodeAfter
    if (next?.isText && next.text?.startsWith(' ')) tr.delete(range.from, range.from + 1)
    tr.insert(0, schema.nodes.block.create({ tag: spec.tag, attrs: spec.attrs }, lifted))
    return tr.setSelection(TextSelection.create(tr.doc, 1 + lifted.size)).scrollIntoView()
  }
  // Not an empty heading: Chrome puts text typed into an empty <h5> inside a <p> after it.
  const placeholder = schema.text(HEADING_PLACEHOLDER)
  const tr = state.tr.insert(0, schema.nodes.block.create({ tag: spec.tag, attrs: spec.attrs }, placeholder))
  return tr.setSelection(TextSelection.create(tr.doc, 1, 1 + placeholder.nodeSize)).scrollIntoView()
}

/** Delete line breaks and spaces at the start and end of the doc's index-th block. */
function trimBlockEdges(tr: Transaction, index: number) {
  let pos = 0
  for (let i = 0; i < index; i++) pos += tr.doc.child(i).nodeSize
  const block = tr.doc.child(index)
  const end = pos + block.nodeSize - 1
  let cut = end
  for (let i = block.childCount - 1; i >= 0; i--) {
    const child = block.child(i)
    const text = child.isText ? child.text ?? '' : null
    const kept = text?.replace(/\s+$/u, '')
    if (child.type !== schema.nodes.hard_break && kept === undefined) break
    cut -= kept === undefined ? child.nodeSize : text!.length - kept.length
    if (kept) break
  }
  if (cut < end) tr.delete(cut, end)
  const start = pos + 1
  let lead = start
  for (let i = 0; i < block.childCount; i++) {
    const child = block.child(i)
    const text = child.isText ? child.text ?? '' : null
    const kept = text?.replace(/^\s+/u, '')
    if (child.type !== schema.nodes.hard_break && kept === undefined) break
    lead += kept === undefined ? child.nodeSize : text!.length - kept.length
    if (kept) break
  }
  if (lead > start) tr.delete(start, lead)
}

/**
 * The Quote tool in a paraphrase paragraph. With text selected inside one block, that text
 * becomes its own quote (or, inside a quote, its own paragraph again), splitting the block
 * around it; with just a caret, or a selection across blocks, whole blocks switch between
 * paragraph and quote. Blocks keep their verse range (data-v).
 */
export function toggleParagraphQuote(state: EditorState): Transaction | null {
  const { $from, $to, empty } = state.selection
  const isBody = (tag: unknown) => tag === 'p' || tag === 'blockquote'
  if (!isBody($from.parent.attrs.tag)) return null // e.g. the heading
  const toQuote = $from.parent.attrs.tag !== 'blockquote'
  const markup = (attrs: ElAttrs) => {
    const verses = attrs['data-v'] ? { 'data-v': attrs['data-v'] } : {}
    return toQuote ? { tag: 'blockquote', attrs: { class: 'pp-poetry', ...verses } } : { tag: 'p', attrs: verses }
  }
  const tr = state.tr
  // Split only where there's text on that side (not just verse anchors, spaces or line breaks).
  const splitBefore = !!$from.parent.textBetween(0, $from.parentOffset).trim()
  const splitAfter = !!$to.parent.textBetween($to.parentOffset, $to.parent.content.size).trim()
  if (empty || $from.parent !== $to.parent || (!splitBefore && !splitAfter)) {
    state.doc.nodesBetween($from.pos, $to.pos, (node, pos) => {
      if (node.type === schema.nodes.block && isBody(node.attrs.tag)) tr.setNodeMarkup(pos, undefined, markup(node.attrs.attrs))
      return false
    })
    return tr.scrollIntoView()
  }
  const attrs = $from.parent.attrs.attrs as ElAttrs
  const index = $from.index(0)
  if (splitAfter) tr.split($to.pos)
  if (splitBefore) tr.split($from.pos)
  const middle = index + (splitBefore ? 1 : 0)
  let pos = 0
  for (let i = 0; i < middle; i++) pos += tr.doc.child(i).nodeSize
  tr.setNodeMarkup(pos, undefined, markup(attrs))
  // The line breaks and spaces left at the cut belong to neither piece.
  for (let i = middle + (splitAfter ? 1 : 0); i >= middle - (splitBefore ? 1 : 0); i--) trimBlockEdges(tr, i)
  let start = 0
  for (let i = 0; i < middle; i++) start += tr.doc.child(i).nodeSize
  return tr.setSelection(TextSelection.create(tr.doc, start + tr.doc.child(middle).nodeSize - 1)).scrollIntoView()
}

// ---------------------------------------------------------------------------
// Names: <span class="rbt-name" style="color: blue;"><span class="name-rbt">Small One</span>
// <span class="name-orig"> ("Paul")</span></span>, as search/name_tags.py writes them. The
// chapter page's Names button shows one half or the other. static/name-tool.js is the same
// form for the verse edit pages.

export type Gender = 'm' | 'f' | ''
export interface NameFields { rendering: string; original: string; gender: Gender }
export interface NameTarget extends NameFields { from: number; to: number; mark: Mark | null }

const NAME_CLASSES = new Set(['rbt-name', 'name-rbt', 'name-orig'])
const NAME_COLORS: Record<Gender, string> = { m: 'color: blue;', f: 'color: #ff00aa;', '': '' }
const BRACKETED = /^\s*[(（]\s*["“”„«»‹›'‘’]+([^()（）]*?)["“”„«»‹›'‘’]+\s*[)）]/

const nameClass = (mark: Mark): string =>
  mark.type === schema.marks.el && NAME_CLASSES.has(mark.attrs.attrs.class) ? mark.attrs.attrs.class : ''

const genderOf = (style = ''): Gender =>
  /blue|#00f\b|#0000ff|rgb\(0, ?0, ?255\)/i.test(style) ? 'm' : /#ff00aa|rgb\(255, ?0, ?170\)/i.test(style) ? 'f' : ''

/** The name pair the caret or selection touches. */
export function nameMarkAt(state: EditorState): Mark | null {
  const { from, to, empty, $from } = state.selection
  let found: Mark | null = null
  const look = (marks: readonly Mark[]) => { found ??= marks.find((mark) => nameClass(mark) === 'rbt-name') ?? null }
  if (empty) {
    look($from.nodeAfter?.marks ?? [])
    look($from.nodeBefore?.marks ?? [])
  } else {
    state.doc.nodesBetween(from, to, (node) => { look(node.marks) })
  }
  return found
}

/** The pair at the caret; or the selected words (or the caret's word) with the ("Original") that follows them. */
export function nameTarget(state: EditorState): NameTarget | null {
  const mark = nameMarkAt(state)
  const at = mark && markExtent(state.doc, mark)
  if (mark && at) {
    let rendering = ''
    let original = ''
    state.doc.nodesBetween(at.from, at.to, (node) => {
      if (!node.isText) return
      if (node.marks.some((m) => nameClass(m) === 'name-orig')) original += node.text
      else rendering += node.text
    })
    return { ...at, mark, rendering, original: BRACKETED.exec(original)?.[1] ?? original.trim(), gender: genderOf(mark.attrs.attrs.style) }
  }
  const range = targetRange(state)
  if (!range) return null
  let { from, to } = range
  const $from = state.doc.resolve(from)
  if (!$from.sameParent(state.doc.resolve(to))) return null
  const text = state.doc.textBetween(from, to, undefined, '\ufffc')
  from += text.length - text.trimStart().length
  to -= text.length - text.trimEnd().length
  if (from >= to) return null
  let gender: Gender = ''
  state.doc.nodesBetween(from, to, (node) => {
    for (const m of node.marks) if (isColor(m)) gender ||= genderOf(m.attrs.attrs.style)
  })
  const after = BRACKETED.exec(state.doc.textBetween(to, $from.end(), undefined, '\ufffc'))
  return { from, to: to + (after?.[0].length ?? 0), mark: null, rendering: text.trim(), original: after?.[1].trim() ?? '', gender }
}

export function applyName(state: EditorState, { rendering, original, gender }: NameFields): Transaction | null {
  const target = nameTarget(state)
  rendering = rendering.trim()
  original = original.trim()
  if (!target || !rendering || !original) return null
  const { from, to } = target
  // Marks round the whole pair stay round it, except its own color.
  const nodes: PMNode[] = []
  const $from = state.doc.resolve(from)
  $from.parent.content.cut(from - $from.start(), to - $from.start()).forEach((node) => { nodes.push(node) })
  const wider = (mark: Mark) => { const all = markExtent(state.doc, mark); return !!all && (all.from < from || all.to > to) }
  const own = (mark: Mark) => !!nameClass(mark) || (isColor(mark) && !wider(mark))
  const around = nodes[0].marks.filter((mark) => !own(mark) && nodes.every((node) => mark.isInSet(node.marks)))
  const pair = createMark(span({ class: 'rbt-name', ...(gender ? { style: NAME_COLORS[gender] } : {}) }))
  const half = createMark(span({ class: 'name-rbt' }))
  // The translated name keeps its inner formatting unless it was retyped.
  const parts: PMNode[] = []
  if (rendering === target.rendering) {
    let left = rendering.length
    for (const node of nodes) {
      if (node.marks.some((mark) => nameClass(mark) === 'name-orig') || left <= 0) continue
      const kept = node.isText ? node.cut(0, Math.min(left, node.nodeSize)) : node
      if (node.isText) left -= kept.nodeSize
      parts.push(kept.mark([...around, pair, half, ...node.marks.filter((mark) => !own(mark) && !around.includes(mark))]))
    }
  } else {
    parts.push(schema.text(rendering, [...around, pair, half]))
  }
  parts.push(schema.text(` ("${original}")`, [...around, pair, createMark(span({ class: 'name-orig' }))]))
  const size = parts.reduce((sum, node) => sum + node.nodeSize, 0)
  const tr = state.tr.replaceWith(from, to, Fragment.fromArray(parts))
  return tr.setSelection(TextSelection.create(tr.doc, from + size)).scrollIntoView()
}

/** Untag the pair: the translated name stays, in its color; the original goes. */
export function removeName(state: EditorState): Transaction | null {
  const target = nameTarget(state)
  if (!target?.mark) return null
  const color = target.gender ? [createMark(span({ style: NAME_COLORS[target.gender] }))] : []
  const parts: PMNode[] = []
  const $from = state.doc.resolve(target.from)
  $from.parent.content.cut(target.from - $from.start(), target.to - $from.start()).forEach((node) => {
    if (node.marks.some((mark) => nameClass(mark) === 'name-orig')) return
    parts.push(node.mark(node.marks.flatMap((mark) => (nameClass(mark) === 'rbt-name' ? color : nameClass(mark) ? [] : [mark]))))
  })
  return state.tr.replaceWith(target.from, target.to, Fragment.fromArray(parts)).scrollIntoView()
}

function recolorName(state: EditorState, mark: Mark, spec: ElSpec | null): Transaction | null {
  const at = markExtent(state.doc, mark)
  if (!at) return null
  const style = spec?.attrs.style
  const next = createMark(span({ class: 'rbt-name', ...(style && style !== mark.attrs.attrs.style ? { style } : {}) }))
  const parts: PMNode[] = []
  const $from = state.doc.resolve(at.from)
  $from.parent.content.cut(at.from - $from.start(), at.to - $from.start()).forEach((node) => {
    parts.push(node.mark(node.marks.map((m) => (m.eq(mark) ? next : m))))
  })
  const tr = state.tr.replaceWith(at.from, at.to, Fragment.fromArray(parts))
  return tr.setSelection(TextSelection.create(tr.doc, state.selection.from, state.selection.to))
}

/**
 * Styling of words (color, bold, italic, hayah), as opposed to spans that lay out a whole
 * line or verse (last_center, centered, poetry-indent), which typed punctuation stays in.
 */
function isWordStyling(mark: Mark): boolean {
  if (mark.type !== schema.marks.el) return false
  if (['strong', 'b', 'em', 'i'].includes(mark.attrs.tag)) return true
  const attrs = mark.attrs.attrs as ElAttrs
  return isColor(mark) || NAME_CLASSES.has(attrs.class) || (mark.attrs.tag === 'span' && Object.keys(attrs).length === 1 && (attrs.class === 'hayah' || attrs.class === 'sun-icon'))
}

/** Punctuation and spaces: typed at the end of a colored/bold word they belong after it, not in it. */
const BOUNDARY_TEXT = /^[\s.,;:!?…)\]—–-]+$/u

/**
 * handleTextInput: typing "." right after `<span style="color: blue;">the Order</span>`
 * would otherwise extend the span (marks are inclusive), storing `the Order.</span>`.
 * Besides coloring the period, a verse that then ends in </span> loses the line break
 * after it on the chapter page (close_text in handle_nt_chapter).
 */
export function typeOutsideEndingMarks(view: EditorView, from: number, to: number, text: string): boolean {
  const { state } = view
  if (state.storedMarks || !BOUNDARY_TEXT.test(text)) return false
  const before = state.doc.resolve(from).nodeBefore
  if (!before?.isText) return false
  const afterMarks = state.doc.resolve(to).nodeAfter?.marks ?? []
  const ending = before.marks.filter((mark) => isWordStyling(mark) && !mark.isInSet(afterMarks))
  if (!ending.length) return false
  const marks = before.marks.filter((mark) => !ending.includes(mark))
  view.dispatch(state.tr.replaceWith(from, to, schema.text(text, marks)).scrollIntoView())
  return true
}
