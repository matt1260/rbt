import { autoUpdate, flip, FloatingPortal, offset, shift, useFloating } from '@floating-ui/react'
import { undoDepth, redoDepth } from 'prosemirror-history'
import type { EditorState } from 'prosemirror-state'
import type { EditorView } from 'prosemirror-view'
import { useLayoutEffect, useState, type FormEvent, type MouseEvent } from 'react'
import { indentMarksAt, isToolActive, nameMarkAt, TOOLS, type Gender, type NameTarget, type Tool } from '../commands'
import { selectedCue, type ChapterEditorController } from '../controller'
import { verseLabel } from '../verseDom'

interface Props {
  controller: ChapterEditorController
  kind: 'verse' | 'paragraph' | 'note' | 'verseNote' | 'footnote'
  verse: string
  view: EditorView
  state: EditorState
}

const GAP = 10

/** Bottom of the reader's own toolbar when it is pinned to the top of the window (0 if none). */
function pinnedTop(): number {
  let bottom = 0
  for (const el of Array.from(document.querySelectorAll<HTMLElement>('.rtb-bar, .rtb-ribbon-inner'))) {
    const box = el.getBoundingClientRect()
    if (box.height && box.top <= 2 && box.bottom > 0) bottom = Math.max(bottom, box.bottom)
  }
  return bottom
}

/**
 * Floating toolbar. For a verse or paraphrase paragraph it sits above the whole block being
 * edited, so it never covers that block's text (pinned above the caret, it hid the line
 * above it: often the word to click next, or the heading). When the block's top is scrolled
 * away it stays just under the reader's toolbar. Notes keep it above the caret.
 */
export function Toolbar({ controller, kind, verse, view, state }: Props) {
  // Sun blocks belong to verses, quotes to paraphrase paragraphs (where h5 is the heading
  // above the paragraph); image notes take inline formatting only.
  // Outside verses the sun is the inline one.
  // The poetry indent is a verse's (base.html .poetry-indent).
  const verseOnly = (tool: Tool) => tool.id !== 'indent' && tool.id !== 'outdent'
  const tools = kind === 'paragraph' ? TOOLS.filter((tool) => tool.id !== 'sun' && verseOnly(tool))
    : kind === 'note' || kind === 'verseNote' || kind === 'footnote' ? TOOLS.filter((tool) => tool.kind !== 'block' && verseOnly(tool))
    : TOOLS.filter((tool) => tool.id !== 'quote' && tool.id !== 'sun-inline')
  const [picking, setPicking] = useState(false)
  const [naming, setNaming] = useState<NameTarget | null>(null)
  const cueSelected = kind === 'paragraph' && selectedCue(state)
  const { refs, floatingStyles, update } = useFloating({
    placement: 'top',
    strategy: 'fixed',
    middleware: [offset(GAP), flip({ padding: 8 }), shift({ padding: 8 })],
    whileElementsMounted: autoUpdate,
  })

  useLayoutEffect(() => {
    const { from, to } = state.selection
    const blockAnchored = kind === 'verse' || kind === 'paragraph'
    refs.setPositionReference({
      contextElement: view.dom,
      getBoundingClientRect() {
        if (blockAnchored) {
          const box = view.dom.getBoundingClientRect()
          const barHeight = refs.floating.current?.offsetHeight ?? 40
          // Room for the bar above the reference, below the reader's toolbar (and inside the window).
          const top = Math.min(Math.max(box.top, pinnedTop() + 8 + barHeight + GAP), Math.max(box.bottom, 0))
          return { x: box.left, y: top, left: box.left, top, right: box.right, bottom: top, width: box.width, height: 0 }
        }
        const start = view.coordsAtPos(from)
        const end = view.coordsAtPos(to, -1)
        const right = Math.abs(start.top - end.top) < 4 ? Math.max(end.right, start.right) : start.right
        return {
          x: start.left,
          y: start.top,
          left: start.left,
          top: start.top,
          right,
          bottom: start.bottom,
          width: right - start.left,
          height: start.bottom - start.top,
        }
      },
    })
    update()
  }, [refs, update, view, state, kind])

  // Keep focus (and the selection) in the editor when a button is pressed.
  const keepFocus = (event: MouseEvent) => event.preventDefault()

  return (
    // Inside the image modal when editing its notes: a modal <dialog> sits above everything else.
    // (The footnote pop-up is an ordinary transformed box, so its toolbar stays in the body, above it.)
    <FloatingPortal root={kind === 'note' || kind === 'verseNote' ? view.dom.closest<HTMLElement>('dialog') : undefined}>
      {/* The row scrolls sideways on narrow screens, so the image picker hangs off this
          wrapper instead (a scrolling box would clip it). */}
      <div ref={refs.setFloating} style={floatingStyles} className="rbt-ce-toolbar-wrap" data-rbt-ui>
        <div
          className="rbt-ce-toolbar"
          role="toolbar"
          aria-label={kind === 'verse' ? `Format verse ${verseLabel(verse)}` : kind === 'note' || kind === 'verseNote' ? 'Format notes' : kind === 'footnote' ? 'Format footnote' : 'Format paragraph'}
          data-rbt-ui
        >
          {tools.map((tool) => {
            const active = isToolActive(state, tool)
            return (
              <button
                key={tool.id}
                type="button"
                className={`rbt-ce-tool rbt-ce-tool--${tool.id}`}
                title={tool.title}
                aria-label={tool.title}
                aria-pressed={(tool.kind === 'color' && !tool.spec) || tool.id === 'outdent' ? undefined : active}
                disabled={tool.id === 'outdent' ? !indentMarksAt(state).length : undefined}
                onMouseDown={keepFocus}
                onClick={() => controller.runTool(tool)}
              >
                {tool.kind === 'color' && tool.spec ? <span className="rbt-ce-swatch" /> : tool.label}
              </button>
            )
          })}
          <button type="button" className="rbt-ce-tool rbt-ce-tool--name" title="Name: the translated name and its original, as one pair"
            aria-pressed={!!nameMarkAt(state)} aria-expanded={!!naming} onMouseDown={keepFocus}
            onClick={() => setNaming(naming ? null : knownName(controller.nameTarget()))}>Name</button>
          {kind === 'paragraph' && (
            <>
              <span className="rbt-ce-divider" />
              {cueSelected ? (
                <button type="button" className="rbt-ce-tool rbt-ce-tool--wide" title="Remove this image cue (Delete). The image stays available to add again."
                  onMouseDown={keepFocus} onClick={controller.removeSelectedCue}>Remove image</button>
              ) : (
                <button type="button" className="rbt-ce-tool rbt-ce-tool--image" title="Add an image cue at the caret" aria-label="Add image"
                  aria-expanded={picking} onMouseDown={keepFocus} onClick={() => setPicking((open) => !open)}>🖼</button>
              )}
            </>
          )}
          <span className="rbt-ce-divider" />
          <button type="button" className="rbt-ce-tool" title="Undo (⌘Z)" aria-label="Undo"
            disabled={!undoDepth(state)} onMouseDown={keepFocus} onClick={controller.undo}>↶</button>
          <button type="button" className="rbt-ce-tool" title="Redo (⇧⌘Z)" aria-label="Redo"
            disabled={!redoDepth(state)} onMouseDown={keepFocus} onClick={controller.redo}>↷</button>
          <span className="rbt-ce-divider" />
          {kind === 'verse' && (
            <a className="rbt-ce-tool rbt-ce-tool--link" href={controller.api.editUrl(verse)} title="Open the verse edit page"
              onMouseDown={keepFocus} onClick={() => controller.done()}>{verse} ↗</a>
          )}
          <button type="button" className="rbt-ce-tool rbt-ce-tool--done" title={`Done (Enter). Esc discards ${kind === 'note' || kind === 'verseNote' ? 'these notes\'' : `this ${kind}'s`} changes.`}
            onMouseDown={keepFocus} onClick={controller.done}>Done</button>
        </div>
        {naming && <NameForm key={naming.from} controller={controller} target={naming} onClose={() => setNaming(null)} />}
        {picking && kind === 'paragraph' && (
          <MediaPicker controller={controller} onPick={(n) => { setPicking(false); controller.insertCue(n) }} />
        )}
      </div>
    </FloatingPortal>
  )
}

/** The same name tagged elsewhere on the page fills in the original and the gender. */
function knownName(target: NameTarget | null): NameTarget | null {
  if (!target || target.original) return target
  const bare = (text: string) => text.trim().replace(/^the\s+/i, '').toLowerCase()
  const twin = Array.from(document.querySelectorAll<HTMLElement>('.rbt-name'))
    .find((el) => bare(el.querySelector('.name-rbt')?.textContent ?? '') === bare(target.rendering))
  const original = twin?.querySelector('.name-orig')?.textContent?.replace(/^[\s(（"“”„«»‹›'‘’]+|[\s)）"“”„«»‹›'‘’]+$/g, '')
  if (!twin || !original) return target
  const color = twin.getAttribute('style') ?? ''
  const gender: Gender = target.gender || (/blue/i.test(color) ? 'm' : /ff00aa|255, ?0, ?170/i.test(color) ? 'f' : '')
  return { ...target, original, gender }
}

const GENDERS: [Gender, string][] = [['m', 'Masculine'], ['f', 'Feminine'], ['', 'No color']]

function NameForm({ controller, target, onClose }: { controller: ChapterEditorController; target: NameTarget; onClose: () => void }) {
  const [rendering, setRendering] = useState(target.rendering)
  const [original, setOriginal] = useState(target.original)
  const [gender, setGender] = useState<Gender>(target.gender)
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!rendering.trim() || !original.trim()) return
    controller.setName({ rendering, original, gender })
    onClose()
  }
  return (
    <form className="rbt-ce-name" onSubmit={submit} onKeyDown={(event) => {
      event.stopPropagation()
      if (event.key === 'Escape') { event.preventDefault(); onClose() }
    }}>
      <label>Translated<input value={rendering} onChange={(event) => setRendering(event.target.value)} /></label>
      <label>Original<input value={original} autoFocus placeholder="Paul" onChange={(event) => setOriginal(event.target.value)} /></label>
      <div className="rbt-ce-name__genders" role="radiogroup" aria-label="Gender">
        {GENDERS.map(([value, label]) => (
          <button key={value} type="button" role="radio" aria-checked={gender === value} data-gender={value} onClick={() => setGender(value)}>{label}</button>
        ))}
      </div>
      <div className="rbt-ce-name__actions">
        {target.mark && <button type="button" onClick={() => { controller.setName(null); onClose() }}>Untag</button>}
        <button type="submit" className="is-primary" disabled={!rendering.trim() || !original.trim()}>{target.mark ? 'Update' : 'Tag name'}</button>
      </div>
    </form>
  )
}

/** The chapter's images; picking one puts its cue at the caret. */
function MediaPicker({ controller, onPick }: { controller: ChapterEditorController; onPick: (n: number) => void }) {
  const choices = controller.mediaChoices()
  const keepFocus = (event: MouseEvent) => event.preventDefault()
  return (
    <div className="rbt-ce-media" role="listbox" aria-label="Chapter images">
      {choices.length === 0 && <p className="rbt-ce-media__empty">This chapter has no images.</p>}
      {choices.map((item) => (
        <button key={item.n} type="button" role="option" aria-selected={false} className="rbt-ce-media__item"
          onMouseDown={keepFocus} onClick={() => onPick(item.n)} title={item.title}>
          {item.thumb ? <img src={item.thumb} alt="" /> : <span className="rbt-ce-media__icon">▶</span>}
          <span className="rbt-ce-media__title">{item.title}</span>
          <span className="rbt-ce-media__placed">{item.placed ? `placed${item.placed > 1 ? ` ×${item.placed}` : ''}` : 'not placed'}</span>
        </button>
      ))}
    </div>
  )
}
