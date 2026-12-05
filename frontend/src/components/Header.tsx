import React, { useEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  BookOpen,
  Check,
  ChevronDown,
  Database,
  FileUp,
  Link2,
  Loader2,
  PanelLeft,
  PanelRight,
  Pencil,
  Sparkles,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import {
  APP_VERSION,
  type IndexedPaper,
  type JumpOrigin,
  type PanelSide,
  type PaperSummary,
} from '../types'

interface HeaderProps {
  paper: IndexedPaper | null
  library: PaperSummary[]
  loading: boolean
  zoom: number
  panelSide: PanelSide
  jumpHistory: JumpOrigin[]
  onUploadFile: (file: File) => void
  onLoadUrl: (url: string) => void
  onLoadSample: () => void
  onSelectPaper: (paperId: string) => void
  onRenamePaper: (paperId: string, newTitle: string) => Promise<void>
  onZoomChange: (nextZoom: number) => void
  onPanelSideChange: (side: PanelSide) => void
  onJumpBack: () => void
}

export const Header: React.FC<HeaderProps> = ({
  paper,
  library,
  loading,
  zoom,
  panelSide,
  jumpHistory,
  onUploadFile,
  onLoadUrl,
  onLoadSample,
  onSelectPaper,
  onRenamePaper,
  onZoomChange,
  onPanelSideChange,
  onJumpBack,
}) => {
  const [urlInput, setUrlInput] = useState('')
  const [libraryOpen, setLibraryOpen] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [draftTitle, setDraftTitle] = useState('')
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const libraryMenuRef = useRef<HTMLDivElement | null>(null)
  const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/i.test(navigator.platform || navigator.userAgent)
  const backShortcutLabel = isMac ? '⌥←' : 'Alt+←'
  const lastJump = jumpHistory.length > 0 ? jumpHistory[jumpHistory.length - 1] : null

  useEffect(() => {
    if (!libraryOpen) return
    const handleOutside = (e: MouseEvent) => {
      if (libraryMenuRef.current && !libraryMenuRef.current.contains(e.target as Node)) {
        setLibraryOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [libraryOpen])

  const handleSubmitUrl = (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = urlInput.trim()
    if (!trimmed || loading) return
    onLoadUrl(trimmed)
  }

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) {
      onUploadFile(file)
      e.target.value = ''
    }
  }

  return (
    <header className="app-header">
      <div className="header-left">
        <div className="brand">
          <BookOpen size={19} className="brand-icon" />
          <span className="brand-name">Research Assistant</span>
          <span className="version-pill" data-testid="app-version" title="Application version">
            v{APP_VERSION}
          </span>
        </div>

        <input
          ref={fileInputRef}
          type="file"
          accept="application/pdf,.pdf"
          className="hidden-input"
          onChange={handleFileChange}
        />

        <button
          type="button"
          className="btn btn-primary"
          disabled={loading}
          onClick={() => fileInputRef.current?.click()}
          title="Upload a local PDF scientific paper"
        >
          <FileUp size={15} />
          <span>Upload PDF</span>
        </button>

        <form className="url-form" onSubmit={handleSubmitUrl}>
          <Link2 size={14} className="url-icon" />
          <input
            type="text"
            className="url-input"
            placeholder="Paste paper URL (arXiv, OpenReview, or .pdf)..."
            value={urlInput}
            onChange={(e) => setUrlInput(e.target.value)}
            disabled={loading}
            aria-label="Scientific paper URL"
          />
          <button
            type="submit"
            className="btn btn-secondary url-submit"
            disabled={loading || !urlInput.trim()}
          >
            {loading ? <Loader2 size={14} className="spin" /> : 'Load'}
          </button>
        </form>

        <button
          type="button"
          className="btn btn-ghost"
          disabled={loading}
          onClick={onLoadSample}
          title="Load built-in sample scientific paper"
        >
          <Sparkles size={14} />
          <span>Sample Paper</span>
        </button>

        <div className="library-dropdown" ref={libraryMenuRef}>
          <button
            type="button"
            className={`btn btn-ghost ${libraryOpen ? 'active-menu-btn' : ''}`}
            disabled={loading}
            onClick={() => setLibraryOpen((o) => !o)}
            aria-expanded={libraryOpen}
            aria-haspopup="menu"
            data-testid="library-menu-btn"
            title="Select a stored paper from the SQLite library"
          >
            <Database size={14} />
            <span>Papers ({library.length})</span>
            <ChevronDown size={13} />
          </button>

          {libraryOpen && (
            <div className="library-menu" role="menu" data-testid="library-menu">
              {library.length === 0 ? (
                <div className="library-empty">
                  No papers stored yet. Upload a PDF, load a URL, or open the sample paper.
                </div>
              ) : (
                library.map((item) => {
                  const isActive = paper?.paper_id === item.paper_id
                  const isEditing = editingId === item.paper_id

                  if (isEditing) {
                    return (
                      <form
                        key={item.paper_id}
                        className="library-edit-form"
                        onSubmit={async (e) => {
                          e.preventDefault()
                          const trimmed = draftTitle.trim()
                          if (!trimmed) return
                          await onRenamePaper(item.paper_id, trimmed)
                          setEditingId(null)
                        }}
                      >
                        <input
                          type="text"
                          className="rename-input"
                          value={draftTitle}
                          onChange={(e) => setDraftTitle(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Escape') {
                              e.stopPropagation()
                              setEditingId(null)
                            }
                          }}
                          autoFocus
                          maxLength={220}
                          aria-label="Edit paper label"
                        />
                        <button
                          type="submit"
                          className="icon-btn icon-btn-sm"
                          title="Save label"
                          disabled={!draftTitle.trim()}
                        >
                          <Check size={14} />
                        </button>
                        <button
                          type="button"
                          className="icon-btn icon-btn-sm"
                          title="Cancel"
                          onClick={() => setEditingId(null)}
                        >
                          <X size={14} />
                        </button>
                      </form>
                    )
                  }

                  return (
                    <div
                      key={item.paper_id}
                      className={`library-item-row ${isActive ? 'library-item-active' : ''}`}
                    >
                      <button
                        type="button"
                        role="menuitem"
                        className="library-item"
                        onClick={() => {
                          setLibraryOpen(false)
                          setEditingId(null)
                          onSelectPaper(item.paper_id)
                        }}
                      >
                        <div className="library-item-top">
                          <span className="library-item-title" title={item.title}>
                            {item.title}
                          </span>
                          <span className={`source-tag source-tag-${item.source_type}`}>
                            {item.source_type}
                          </span>
                        </div>
                        <div className="library-item-meta" title={item.source}>
                          <span>
                            {item.num_pages}p · {item.variable_count} vars · {item.function_count} funcs · {item.equation_count} eqs
                          </span>
                        </div>
                      </button>
                      <button
                        type="button"
                        className="library-rename-btn"
                        title="Rename paper label"
                        aria-label={`Rename ${item.title}`}
                        onClick={(e) => {
                          e.stopPropagation()
                          setEditingId(item.paper_id)
                          setDraftTitle(item.title)
                        }}
                      >
                        <Pencil size={13} />
                      </button>
                    </div>
                  )
                })
              )}
            </div>
          )}
        </div>
      </div>

      <div className="header-right">
        {lastJump && (
          <button
            type="button"
            className="btn btn-back"
            onClick={onJumpBack}
            title={`Return to ${lastJump.label} on page ${lastJump.page} (${backShortcutLabel} or ${isMac ? '⌘[' : 'Ctrl+['})`}
            data-testid="jump-back-btn"
          >
            <ArrowLeft size={14} />
            <span>Back to p. {lastJump.page}</span>
            <kbd className="kbd-hint">{backShortcutLabel}</kbd>
          </button>
        )}

        {paper && (
          <>
            <span
              className="index-badge"
              title="Variables, functions, equations, and references indexed across this paper"
            >
              {paper.variable_count} vars · {paper.function_count} funcs · {paper.equation_count} eqs
              {typeof paper.reference_count === 'number' && paper.reference_count > 0
                ? ` · ${paper.reference_count} refs`
                : ''}
            </span>

            <div className="zoom-controls" aria-label="Zoom controls">
              <button
                type="button"
                className="icon-btn"
                onClick={() => onZoomChange(Math.max(0.6, +(zoom - 0.15).toFixed(2)))}
                title="Zoom out"
                aria-label="Zoom out"
              >
                <ZoomOut size={15} />
              </button>
              <span className="zoom-value">{Math.round(zoom * 100)}%</span>
              <button
                type="button"
                className="icon-btn"
                onClick={() => onZoomChange(Math.min(2.2, +(zoom + 0.15).toFixed(2)))}
                title="Zoom in"
                aria-label="Zoom in"
              >
                <ZoomIn size={15} />
              </button>
            </div>
          </>
        )}

        <div className="side-switcher" role="group" aria-label="Side panel position">
          <button
            type="button"
            className={`side-btn ${panelSide === 'left' ? 'active' : ''}`}
            onClick={() => onPanelSideChange('left')}
            title="Dock side panel on the left"
            aria-pressed={panelSide === 'left'}
          >
            <PanelLeft size={15} />
            <span>Left</span>
          </button>
          <button
            type="button"
            className={`side-btn ${panelSide === 'right' ? 'active' : ''}`}
            onClick={() => onPanelSideChange('right')}
            title="Dock side panel on the right"
            aria-pressed={panelSide === 'right'}
          >
            <PanelRight size={15} />
            <span>Right</span>
          </button>
        </div>
      </div>
    </header>
  )
}
