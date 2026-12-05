import React, { useRef, useState } from 'react'
import {
  Bookmark,
  Check,
  Download,
  Pencil,
  Plus,
  Quote,
  StickyNote,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import type {
  ActiveVariableMatch,
  IndexedPaper,
  PanelSide,
  PaperNote,
  PaperSection,
  SelectedExcerpt,
} from '../types'

interface SidePanelProps {
  side: PanelSide
  paper: IndexedPaper | null
  activeMatch: ActiveVariableMatch | null
  notes: PaperNote[]
  selectedExcerpt: SelectedExcerpt | null
  onClearSelectedExcerpt: () => void
  onSaveNotes: (nextNotes: PaperNote[]) => Promise<void>
  onExportNotes: () => void
  onImportNotes: (file: File) => Promise<void>
  onJumpToSection: (tokenIndex: number, page: number, label: string) => void
}

function renderSymbol(symbol: string): React.ReactNode {
  let text = symbol
  let combining = ''
  if (text.startsWith('~') && text.length > 1) {
    text = text.slice(1)
    combining = '\u0303' // combining tilde
  } else if (text.startsWith('^') && text.length > 1) {
    text = text.slice(1)
    combining = '\u0302' // combining circumflex
  }

  const underscoreIdx = text.indexOf('_')
  if (underscoreIdx > 0 && underscoreIdx < text.length - 1) {
    const base = text.slice(0, underscoreIdx)
    const sub = text.slice(underscoreIdx + 1)
    return (
      <>
        {base}
        {combining}
        <sub>{sub}</sub>
      </>
    )
  }
  return `${text}${combining}`
}

function renderHighlightedContext(context: string, symbol: string): React.ReactNode {
  const escaped = symbol.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const re = new RegExp(`(?<![A-Za-z0-9_])(${escaped})(?![A-Za-z0-9_])`, 'g')
  const parts = context.split(re)
  if (parts.length <= 1) return context
  return parts.map((part, i) =>
    part === symbol ? (
      <mark key={i} className="context-mark">
        {renderSymbol(part)}
      </mark>
    ) : (
      <React.Fragment key={i}>{part}</React.Fragment>
    ),
  )
}

function renderDefinitionCard(activeMatch: ActiveVariableMatch | null): React.ReactNode {
  if (!activeMatch) return null

  if (activeMatch.matchType === 'reference') {
    const { reference } = activeMatch
    return (
      <div className="definition-card" data-testid="definition-card" data-kind="reference">
        <div className="def-meta-row">
          <span className="def-kind-badge def-kind-reference">Reference</span>
          <span className="def-page-badge">Page {reference.page}</span>
        </div>

        <div className="def-header">
          <span className="def-symbol def-symbol-reference" data-testid="def-symbol">
            [{reference.number}]
          </span>
        </div>

        <p className="def-reference-text" data-testid="def-reference-text">
          {reference.text}
        </p>
      </div>
    )
  }

  if (activeMatch.matchType === 'equation') {
    const { equation } = activeMatch
    return (
      <div className="definition-card" data-testid="definition-card" data-kind="equation">
        <div className="def-meta-row">
          <span className="def-kind-badge def-kind-equation">Equation</span>
          <span className="def-page-badge">Defined on page {equation.page}</span>
        </div>

        <div className="def-header">
          <span className="def-symbol def-symbol-equation" data-testid="def-symbol">
            Eq. ({equation.number})
          </span>
        </div>

        <div className="def-formula-box" data-testid="def-formula">
          {equation.formula}
        </div>
      </div>
    )
  }

  const isFunction = activeMatch.matchType === 'function'
  const displaySignature =
    isFunction && activeMatch.formulaEntry?.signature
      ? activeMatch.formulaEntry.signature
      : null
  const displayFormula = activeMatch.formulaEntry?.formula || activeMatch.primary.formula
  const primaryMeaning =
    displayFormula && activeMatch.primary.definition === displayFormula
      ? null
      : activeMatch.primary.definition

  return (
    <div
      className="definition-card"
      data-testid="definition-card"
      data-kind={activeMatch.matchType}
    >
      <div className="def-meta-row">
        <span className={`def-kind-badge def-kind-${activeMatch.matchType}`}>
          {isFunction ? 'Function' : 'Variable'}
        </span>
        <span className="def-page-badge">
          Defined on page {activeMatch.primary.page}
        </span>
      </div>

      <div className="def-header">
        <span className="def-symbol" data-testid="def-symbol">
          {displaySignature ? displaySignature : renderSymbol(activeMatch.symbol)}
        </span>
        {activeMatch.formulaEntry?.equation_number && (
          <span className="def-eq-ref-badge">
            Eq. ({activeMatch.formulaEntry.equation_number})
          </span>
        )}
      </div>

      {primaryMeaning && (
        <div className="def-meaning" data-testid="def-meaning">
          {primaryMeaning}
        </div>
      )}

      {displayFormula && (
        <div className="def-formula-box" data-testid="def-formula">
          {displayFormula}
        </div>
      )}

      <div className="def-context-block">
        <div className="def-context-label">Source context</div>
        <p className="def-context-text">
          {renderHighlightedContext(activeMatch.primary.context, activeMatch.symbol)}
        </p>
      </div>

      {activeMatch.additional.length > 0 && (
        <div className="def-additional">
          <div className="def-context-label">Also described as</div>
          <ul className="def-additional-list">
            {activeMatch.additional.map((item, idx) => (
              <li key={`${item.token_index}-${idx}`}>
                <span>{item.definition}</span>
                <span className="def-mini-page">p. {item.page}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

/**
 * Side panel split into:
 * - Upper third (1/3): Definition display (strictly blank when not hovering a defined item).
 * - Lower two-thirds (2/3): Paper notes (unlinked or linked to a section) with JSON export/import.
 */
export const SidePanel: React.FC<SidePanelProps> = ({
  side,
  paper,
  activeMatch,
  notes,
  selectedExcerpt,
  onClearSelectedExcerpt,
  onSaveNotes,
  onExportNotes,
  onImportNotes,
  onJumpToSection,
}) => {
  const [draftContent, setDraftContent] = useState('')
  const [selectedSectionKey, setSelectedSectionKey] = useState<string>('')
  const [customSection, setCustomSection] = useState('')
  const [filterSection, setFilterSection] = useState<string>('all')
  const [editingNoteId, setEditingNoteId] = useState<string | null>(null)
  const [editDraft, setEditDraft] = useState('')
  const [editSectionKey, setEditSectionKey] = useState<string>('')
  const [editCustomSection, setEditCustomSection] = useState('')
  const importInputRef = useRef<HTMLInputElement | null>(null)

  const sections: PaperSection[] = paper?.sections ?? []

  const resolveSection = (key: string, customText: string) => {
    if (!key) {
      return {
        section_id: null,
        section_title: null,
        section_page: null,
        section_token_index: null,
      }
    }
    if (key === '__custom__') {
      const label = customText.trim()
      return {
        section_id: label ? `custom:${label}` : null,
        section_title: label || null,
        section_page: null,
        section_token_index: null,
      }
    }
    const found = sections.find((s) => s.id === key)
    if (found) {
      return {
        section_id: found.id,
        section_title: found.title,
        section_page: found.page,
        section_token_index: found.token_index,
      }
    }
    return {
      section_id: null,
      section_title: null,
      section_page: null,
      section_token_index: null,
    }
  }

  const handleAddNote = async (e?: React.FormEvent) => {
    if (e) e.preventDefault()
    const content = draftContent.trim()
    if (!content || !paper) return

    const now = new Date().toISOString()
    const sec = resolveSection(selectedSectionKey, customSection)
    const newNote: PaperNote = {
      id: `note-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      content,
      ...sec,
      selected_text: selectedExcerpt?.text ?? null,
      selected_page: selectedExcerpt?.page ?? null,
      selected_token_index: selectedExcerpt?.token_index ?? null,
      created_at: now,
      updated_at: now,
    }
    await onSaveNotes([newNote, ...notes])
    setDraftContent('')
    if (selectedExcerpt) {
      onClearSelectedExcerpt()
    }
    if (selectedSectionKey === '__custom__') {
      setCustomSection('')
    }
  }

  const handleDeleteNote = async (noteId: string) => {
    await onSaveNotes(notes.filter((n) => n.id !== noteId))
  }

  const startEditingNote = (note: PaperNote) => {
    setEditingNoteId(note.id)
    setEditDraft(note.content)
    if (!note.section_title) {
      setEditSectionKey('')
      setEditCustomSection('')
    } else if (note.section_id && sections.some((s) => s.id === note.section_id)) {
      setEditSectionKey(note.section_id)
      setEditCustomSection('')
    } else {
      setEditSectionKey('__custom__')
      setEditCustomSection(note.section_title)
    }
  }

  const handleSaveEdit = async (noteId: string) => {
    const trimmed = editDraft.trim()
    if (!trimmed) return
    const sec = resolveSection(editSectionKey, editCustomSection)
    const now = new Date().toISOString()
    const nextNotes = notes.map((n) =>
      n.id === noteId ? { ...n, content: trimmed, ...sec, updated_at: now } : n,
    )
    await onSaveNotes(nextNotes)
    setEditingNoteId(null)
  }

  const filteredNotes = notes.filter((note) => {
    if (filterSection === 'all') return true
    if (filterSection === 'unlinked') return !note.section_title
    return note.section_id === filterSection || note.section_title === filterSection
  })

  return (
    <aside
      className={`side-panel side-panel-${side}`}
      aria-label="Definition and notes panel"
      data-testid="side-panel"
      data-side={side}
    >
      {/* Upper third (1/3): Definitions only — intentionally empty when nothing matched */}
      <section
        className="side-panel-definitions"
        aria-label="Hovered definition"
        data-testid="definitions-pane"
      >
        {renderDefinitionCard(activeMatch)}
      </section>

      {/* Lower two-thirds (2/3): Notes for the active paper */}
      <section
        className="side-panel-notes"
        aria-label="Paper notes"
        data-testid="notes-pane"
      >
        {paper ? (
          <>
            <div className="notes-header">
              <div className="notes-title-group">
                <StickyNote size={15} className="notes-icon" />
                <span className="notes-title">Notes</span>
                <span className="notes-count">{notes.length}</span>
              </div>

              <div className="notes-io-actions">
                <input
                  ref={importInputRef}
                  type="file"
                  accept="application/json,.json"
                  className="hidden-input"
                  onChange={(e) => {
                    const file = e.target.files?.[0]
                    if (file) {
                      onImportNotes(file)
                      e.target.value = ''
                    }
                  }}
                />
                <button
                  type="button"
                  className="mini-action-btn"
                  onClick={onExportNotes}
                  title="Export paper notes to JSON"
                  data-testid="export-notes-btn"
                >
                  <Download size={12} />
                  <span>Export</span>
                </button>
                <button
                  type="button"
                  className="mini-action-btn"
                  onClick={() => importInputRef.current?.click()}
                  title="Import paper notes from JSON"
                  data-testid="import-notes-btn"
                >
                  <Upload size={12} />
                  <span>Import</span>
                </button>
              </div>
            </div>

            <form className="note-composer" onSubmit={handleAddNote}>
              {selectedExcerpt && (
                <div className="linked-excerpt-chip" data-testid="linked-excerpt-chip">
                  <div className="linked-excerpt-header">
                    <span className="linked-excerpt-label">
                      <Quote size={11} />
                      <span>
                        Linked text
                        {selectedExcerpt.page ? ` (p. ${selectedExcerpt.page})` : ''}
                      </span>
                    </span>
                    <button
                      type="button"
                      className="icon-btn icon-btn-sm"
                      title="Unlink selected text"
                      aria-label="Unlink selected text"
                      onClick={onClearSelectedExcerpt}
                    >
                      <X size={12} />
                    </button>
                  </div>
                  <div className="linked-excerpt-text" title={selectedExcerpt.text}>
                    “{selectedExcerpt.text}”
                  </div>
                </div>
              )}

              <div className="note-section-row">
                <select
                  className="note-section-select"
                  value={selectedSectionKey}
                  onChange={(e) => setSelectedSectionKey(e.target.value)}
                  aria-label="Link note to section"
                  data-testid="note-section-select"
                >
                  <option value="">Unlinked (General note)</option>
                  {sections.map((sec) => (
                    <option key={sec.id} value={sec.id}>
                      {sec.title} (p. {sec.page})
                    </option>
                  ))}
                  <option value="__custom__">Custom section…</option>
                </select>
              </div>

              {selectedSectionKey === '__custom__' && (
                <input
                  type="text"
                  className="note-custom-section-input"
                  placeholder="Enter section name (e.g. Section 3.2)..."
                  value={customSection}
                  onChange={(e) => setCustomSection(e.target.value)}
                  maxLength={120}
                  aria-label="Custom section name"
                />
              )}

              <textarea
                className="note-textarea"
                rows={3}
                placeholder="Write a note for this paper… (⌘Enter / Ctrl+Enter to add)"
                value={draftContent}
                onChange={(e) => setDraftContent(e.target.value)}
                onKeyDown={(e) => {
                  if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
                    e.preventDefault()
                    handleAddNote()
                  }
                }}
                data-testid="note-textarea"
              />

              <div className="note-composer-footer">
                <button
                  type="submit"
                  className="btn btn-primary btn-sm"
                  disabled={!draftContent.trim()}
                  data-testid="add-note-btn"
                >
                  <Plus size={14} />
                  <span>Add Note</span>
                </button>
              </div>
            </form>

            {notes.length > 0 && (
              <div className="notes-filter-bar">
                <select
                  className="notes-filter-select"
                  value={filterSection}
                  onChange={(e) => setFilterSection(e.target.value)}
                  aria-label="Filter notes by section"
                >
                  <option value="all">All notes ({notes.length})</option>
                  <option value="unlinked">
                    Unlinked ({notes.filter((n) => !n.section_title).length})
                  </option>
                  {sections.map((sec) => {
                    const count = notes.filter((n) => n.section_id === sec.id).length
                    if (count === 0) return null
                    return (
                      <option key={sec.id} value={sec.id}>
                        {sec.title} ({count})
                      </option>
                    )
                  })}
                </select>
              </div>
            )}

            <div className="notes-list" data-testid="notes-list">
              {filteredNotes.length === 0 ? (
                <div className="notes-empty">
                  {notes.length === 0
                    ? 'No notes yet for this paper.'
                    : 'No notes match this section filter.'}
                </div>
              ) : (
                filteredNotes.map((note) => {
                  const isEditing = editingNoteId === note.id
                  return (
                    <article key={note.id} className="note-card" data-testid="note-card">
                      {isEditing ? (
                        <div className="note-edit-box">
                          <select
                            className="note-section-select"
                            value={editSectionKey}
                            onChange={(e) => setEditSectionKey(e.target.value)}
                          >
                            <option value="">Unlinked (General note)</option>
                            {sections.map((sec) => (
                              <option key={sec.id} value={sec.id}>
                                {sec.title} (p. {sec.page})
                              </option>
                            ))}
                            <option value="__custom__">Custom section…</option>
                          </select>
                          {editSectionKey === '__custom__' && (
                            <input
                              type="text"
                              className="note-custom-section-input"
                              value={editCustomSection}
                              onChange={(e) => setEditCustomSection(e.target.value)}
                              placeholder="Section name..."
                            />
                          )}
                          <textarea
                            className="note-textarea"
                            rows={3}
                            value={editDraft}
                            onChange={(e) => setEditDraft(e.target.value)}
                            autoFocus
                          />
                          <div className="note-edit-actions">
                            <button
                              type="button"
                              className="mini-action-btn"
                              onClick={() => handleSaveEdit(note.id)}
                              disabled={!editDraft.trim()}
                            >
                              <Check size={12} />
                              <span>Save</span>
                            </button>
                            <button
                              type="button"
                              className="mini-action-btn"
                              onClick={() => setEditingNoteId(null)}
                            >
                              <X size={12} />
                              <span>Cancel</span>
                            </button>
                          </div>
                        </div>
                      ) : (
                        <>
                          <div className="note-card-header">
                            {note.section_title ? (
                              note.section_token_index !== null && note.section_page !== null ? (
                                <button
                                  type="button"
                                  className="note-section-badge note-section-linked"
                                  title={`Jump to ${note.section_title} (p. ${note.section_page})`}
                                  onClick={() =>
                                    onJumpToSection(
                                      note.section_token_index!,
                                      note.section_page!,
                                      note.section_title!,
                                    )
                                  }
                                >
                                  <Bookmark size={11} />
                                  <span>{note.section_title}</span>
                                </button>
                              ) : (
                                <span className="note-section-badge note-section-linked">
                                  <Bookmark size={11} />
                                  <span>{note.section_title}</span>
                                </span>
                              )
                            ) : (
                              <span className="note-section-badge note-section-unlinked">
                                Unlinked
                              </span>
                            )}

                            <div className="note-card-actions">
                              <button
                                type="button"
                                className="icon-btn icon-btn-sm"
                                title="Edit note"
                                onClick={() => startEditingNote(note)}
                              >
                                <Pencil size={12} />
                              </button>
                              <button
                                type="button"
                                className="icon-btn icon-btn-sm"
                                title="Delete note"
                                onClick={() => handleDeleteNote(note.id)}
                              >
                                <Trash2 size={12} />
                              </button>
                            </div>
                          </div>

                          {note.selected_text && (
                            note.selected_token_index !== null &&
                            note.selected_token_index !== undefined &&
                            note.selected_page !== null &&
                            note.selected_page !== undefined ? (
                              <button
                                type="button"
                                className="note-quote-block note-quote-clickable"
                                title={`Jump to quoted passage on page ${note.selected_page}`}
                                onClick={() =>
                                  onJumpToSection(
                                    note.selected_token_index!,
                                    note.selected_page!,
                                    `Quote (p. ${note.selected_page})`,
                                  )
                                }
                              >
                                <span className="note-quote-text">“{note.selected_text}”</span>
                                <span className="note-quote-page">p. {note.selected_page}</span>
                              </button>
                            ) : (
                              <div className="note-quote-block">
                                <span className="note-quote-text">“{note.selected_text}”</span>
                                {note.selected_page && (
                                  <span className="note-quote-page">p. {note.selected_page}</span>
                                )}
                              </div>
                            )
                          )}

                          <p className="note-card-content">{note.content}</p>
                        </>
                      )}
                    </article>
                  )
                })
              )}
            </div>
          </>
        ) : null}
      </section>
    </aside>
  )
}
