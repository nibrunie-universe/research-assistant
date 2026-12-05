import React, { useRef, useState } from 'react'
import {
  ArrowLeft,
  BookOpen,
  FileUp,
  Link2,
  Loader2,
  PanelLeft,
  PanelRight,
  Sparkles,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import { APP_VERSION, type IndexedPaper, type JumpOrigin, type PanelSide } from '../types'

interface HeaderProps {
  paper: IndexedPaper | null
  loading: boolean
  zoom: number
  panelSide: PanelSide
  jumpHistory: JumpOrigin[]
  onUploadFile: (file: File) => void
  onLoadUrl: (url: string) => void
  onLoadSample: () => void
  onZoomChange: (nextZoom: number) => void
  onPanelSideChange: (side: PanelSide) => void
  onJumpBack: () => void
}

export const Header: React.FC<HeaderProps> = ({
  paper,
  loading,
  zoom,
  panelSide,
  jumpHistory,
  onUploadFile,
  onLoadUrl,
  onLoadSample,
  onZoomChange,
  onPanelSideChange,
  onJumpBack,
}) => {
  const [urlInput, setUrlInput] = useState('')
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/i.test(navigator.platform || navigator.userAgent)
  const backShortcutLabel = isMac ? '⌥←' : 'Alt+←'
  const lastJump = jumpHistory.length > 0 ? jumpHistory[jumpHistory.length - 1] : null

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
          <span className="brand-name">Paper Reader</span>
          <span className="version-pill" data-testid="app-version" title="Application version">
            v{paper?.version || APP_VERSION}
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
              title="Variables, functions, and equations indexed across this paper"
            >
              {paper.variable_count} vars · {paper.function_count} funcs · {paper.equation_count} eqs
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
