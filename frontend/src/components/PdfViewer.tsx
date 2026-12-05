import React, { useEffect, useRef, useState } from 'react'
import { GlobalWorkerOptions, getDocument, type PDFDocumentProxy } from 'pdfjs-dist'
import { Check, Download, FileUp, Loader2, Pencil, RefreshCw, Upload, X } from 'lucide-react'
import type { ActiveVariableMatch, IndexedPaper, PaperPage, PaperToken } from '../types'

GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.min.mjs',
  import.meta.url,
).toString()

interface PdfPageViewProps {
  pdfDoc: PDFDocumentProxy
  pageData: PaperPage
  zoom: number
  activeMatch: ActiveVariableMatch | null
  highlightedTokenIndex: number | null
  onTokenHover: (token: PaperToken) => void
  onTokenLeave: () => void
  onTokenClick: (token: PaperToken) => void
}

const PdfPageView: React.FC<PdfPageViewProps> = ({
  pdfDoc,
  pageData,
  zoom,
  activeMatch,
  highlightedTokenIndex,
  onTokenHover,
  onTokenLeave,
  onTokenClick,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const [renderedSize, setRenderedSize] = useState<{ w: number; h: number }>({
    w: pageData.width * zoom,
    h: pageData.height * zoom,
  })

  useEffect(() => {
    let cancelled = false
    let renderTask: { cancel: () => void; promise: Promise<void> } | null = null

    async function renderPage() {
      try {
        const pdfPage = await pdfDoc.getPage(pageData.page)
        if (cancelled) return

        const viewport = pdfPage.getViewport({ scale: zoom })
        const dpr = window.devicePixelRatio || 1
        const canvas = canvasRef.current
        if (!canvas) return

        canvas.width = Math.floor(viewport.width * dpr)
        canvas.height = Math.floor(viewport.height * dpr)
        canvas.style.width = `${viewport.width}px`
        canvas.style.height = `${viewport.height}px`

        setRenderedSize({ w: viewport.width, h: viewport.height })

        const ctx = canvas.getContext('2d')
        if (!ctx) return
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

        renderTask = pdfPage.render({
          canvasContext: ctx,
          viewport,
          canvas,
        })
        await renderTask.promise
      } catch (err: unknown) {
        if (err && typeof err === 'object' && 'name' in err && err.name === 'RenderingCancelledException') {
          return
        }
        // Ignore transient cancellation errors
      }
    }

    renderPage()
    return () => {
      cancelled = true
      if (renderTask) {
        try {
          renderTask.cancel()
        } catch {
          // ignore
        }
      }
    }
  }, [pdfDoc, pageData.page, zoom])

  const hoveredIndex = activeMatch?.hoveredToken.index ?? -1
  const hoveredJumpTitle = activeMatch
    ? activeMatch.matchType === 'reference'
      ? `Click to jump to Ref. [${activeMatch.reference.number}] on page ${activeMatch.reference.page}`
      : activeMatch.matchType === 'equation'
        ? `Click to jump to Eq. (${activeMatch.equation.number}) on page ${activeMatch.equation.page}`
        : `Click to jump to definition on page ${activeMatch.primary.page}`
    : undefined

  return (
    <div
      className="pdf-page-container"
      style={{ width: `${renderedSize.w}px`, height: `${renderedSize.h}px` }}
      onMouseLeave={onTokenLeave}
      data-page-number={pageData.page}
    >
      <canvas ref={canvasRef} className="pdf-canvas" />
      <div className="token-overlay">
        {pageData.tokens.map((tok) => {
          const isMatched = hoveredIndex === tok.index
          const isJumpTarget = highlightedTokenIndex === tok.index
          const boxHeightPx = Math.max((tok.y1 - tok.y0) * renderedSize.h, 8)
          return (
            <span
              key={tok.index}
              className={`token-box ${isMatched ? 'token-box-defined' : ''} ${isJumpTarget ? 'token-box-jump-target' : ''}`}
              style={{
                left: `${tok.x0 * 100}%`,
                top: `${tok.y0 * 100}%`,
                width: `${Math.max((tok.x1 - tok.x0) * 100, 0.55)}%`,
                height: `${Math.max((tok.y1 - tok.y0) * 100, 0.9)}%`,
                fontSize: `${Math.max(boxHeightPx * 0.85, 6)}px`,
                lineHeight: `${boxHeightPx}px`,
              }}
              data-token-index={tok.index}
              data-token-text={tok.normalized}
              title={isMatched ? hoveredJumpTitle : undefined}
              onMouseEnter={() => onTokenHover(tok)}
              onMouseLeave={onTokenLeave}
              onClick={() => {
                const selection = window.getSelection()
                if (selection && selection.toString().trim().length > 0) {
                  return
                }
                onTokenClick(tok)
              }}
            >
              {tok.text}{' '}
            </span>
          )
        })}
      </div>
      <div className="page-number-pill">Page {pageData.page}</div>
    </div>
  )
}

interface PdfViewerProps {
  paper: IndexedPaper | null
  loading: boolean
  error: string | null
  zoom: number
  activeMatch: ActiveVariableMatch | null
  highlightedTokenIndex: number | null
  mainFrameRef: React.RefObject<HTMLElement | null>
  onTokenHover: (token: PaperToken) => void
  onTokenLeave: () => void
  onTokenClick: (token: PaperToken) => void
  onDropFile: (file: File) => void
  onLoadSample: () => void
  onReparse: () => void
  onRenamePaper: (paperId: string, newTitle: string) => Promise<void>
  onImportAnnotations: (file: File) => void
  onExportAnnotations: () => void
}

export const PdfViewer: React.FC<PdfViewerProps> = ({
  paper,
  loading,
  error,
  zoom,
  activeMatch,
  highlightedTokenIndex,
  mainFrameRef,
  onTokenHover,
  onTokenLeave,
  onTokenClick,
  onDropFile,
  onLoadSample,
  onReparse,
  onRenamePaper,
  onImportAnnotations,
  onExportAnnotations,
}) => {
  const [pdfDoc, setPdfDoc] = useState<PDFDocumentProxy | null>(null)
  const [pdfLoading, setPdfLoading] = useState(false)
  const [dragOver, setDragOver] = useState(false)
  const [editingTitle, setEditingTitle] = useState(false)
  const [titleDraft, setTitleDraft] = useState('')
  const jsonInputRef = useRef<HTMLInputElement | null>(null)

  useEffect(() => {
    setEditingTitle(false)
  }, [paper?.paper_id])

  useEffect(() => {
    if (!paper) {
      setPdfDoc(null)
      return
    }
    let cancelled = false
    let loadedDoc: PDFDocumentProxy | null = null
    setPdfLoading(true)

    const loadingTask = getDocument({ url: paper.pdf_url })
    loadingTask.promise
      .then((doc) => {
        if (cancelled) {
          doc.destroy()
          return
        }
        loadedDoc = doc
        setPdfDoc(doc)
        setPdfLoading(false)
      })
      .catch(() => {
        if (!cancelled) {
          setPdfLoading(false)
        }
      })

    return () => {
      cancelled = true
      loadingTask.destroy()
      if (loadedDoc) {
        loadedDoc.destroy()
      }
    }
  }, [paper])

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(true)
  }

  const handleDragLeave = () => {
    setDragOver(false)
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(false)
    const file = e.dataTransfer.files?.[0]
    if (file && (file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf'))) {
      onDropFile(file)
    }
  }

  return (
    <main
      ref={mainFrameRef}
      className={`main-frame ${dragOver ? 'drag-over' : ''}`}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      aria-label="Paper viewer"
    >
      {error && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}

      {loading || pdfLoading ? (
        <div className="center-state">
          <Loader2 size={28} className="spin" />
          <p>{loading ? 'Indexing paper and extracting variable definitions…' : 'Rendering PDF pages…'}</p>
        </div>
      ) : !paper ? (
        <div className="empty-state">
          <div className="empty-card">
            <div className="empty-icon-wrap">
              <FileUp size={28} />
            </div>
            <h1>Read scientific papers with instant variable definitions</h1>
            <p>
              Upload a PDF, paste a link to a paper (arXiv, OpenReview, or direct PDF), or drop a
              file here. Hover over any variable in the paper to see its prior definition in the
              side panel.
            </p>
            <div className="empty-actions">
              <button type="button" className="btn btn-primary" onClick={onLoadSample}>
                Try Sample Paper
              </button>
            </div>
          </div>
        </div>
      ) : (
        <div className="pages-scroll">
          <div className="paper-title-bar">
            <div className="paper-title-left">
              {editingTitle ? (
                <form
                  className="inline-rename-form"
                  onSubmit={async (e) => {
                    e.preventDefault()
                    const trimmed = titleDraft.trim()
                    if (!trimmed) return
                    await onRenamePaper(paper.paper_id, trimmed)
                    setEditingTitle(false)
                  }}
                >
                  <input
                    type="text"
                    className="rename-input"
                    value={titleDraft}
                    onChange={(e) => setTitleDraft(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Escape') {
                        e.stopPropagation()
                        setEditingTitle(false)
                      }
                    }}
                    autoFocus
                    maxLength={220}
                    aria-label="Paper label"
                    data-testid="paper-label-input"
                  />
                  <button
                    type="submit"
                    className="icon-btn icon-btn-sm"
                    title="Save label"
                    disabled={!titleDraft.trim()}
                    data-testid="save-label-btn"
                  >
                    <Check size={14} />
                  </button>
                  <button
                    type="button"
                    className="icon-btn icon-btn-sm"
                    title="Cancel"
                    onClick={() => setEditingTitle(false)}
                  >
                    <X size={14} />
                  </button>
                </form>
              ) : (
                <>
                  <span
                    className="paper-title-text"
                    title={`${paper.title} (double-click to rename)`}
                    onDoubleClick={() => {
                      setTitleDraft(paper.title)
                      setEditingTitle(true)
                    }}
                  >
                    {paper.title}
                  </span>
                  <button
                    type="button"
                    className="icon-btn icon-btn-sm"
                    title="Change paper label"
                    aria-label="Change paper label"
                    data-testid="rename-paper-btn"
                    onClick={() => {
                      setTitleDraft(paper.title)
                      setEditingTitle(true)
                    }}
                  >
                    <Pencil size={13} />
                  </button>
                </>
              )}
              <span className="paper-pages-meta">
                {paper.num_pages} {paper.num_pages === 1 ? 'page' : 'pages'}
              </span>
              {paper.cached && (
                <span
                  className="cache-pill"
                  title="Loaded from stored JSON / SQLite annotations cache"
                  data-testid="cached-badge"
                >
                  Cached
                </span>
              )}
            </div>

            <div className="paper-actions">
              <input
                ref={jsonInputRef}
                type="file"
                accept="application/json,.json"
                className="hidden-input"
                onChange={(e) => {
                  const file = e.target.files?.[0]
                  if (file) {
                    onImportAnnotations(file)
                    e.target.value = ''
                  }
                }}
              />
              <button
                type="button"
                className="mini-action-btn"
                onClick={onReparse}
                disabled={loading}
                title="Force re-parse the PDF and regenerate stored JSON annotations"
                data-testid="reparse-btn"
              >
                <RefreshCw size={13} />
                <span>Reparse</span>
              </button>
              <button
                type="button"
                className="mini-action-btn"
                onClick={onExportAnnotations}
                disabled={loading}
                title="Export stored annotations as JSON"
                data-testid="export-json-btn"
              >
                <Download size={13} />
                <span>Export JSON</span>
              </button>
              <button
                type="button"
                className="mini-action-btn"
                onClick={() => jsonInputRef.current?.click()}
                disabled={loading}
                title="Import annotations from a JSON file"
                data-testid="import-json-btn"
              >
                <Upload size={13} />
                <span>Import JSON</span>
              </button>
            </div>
          </div>

          {pdfDoc &&
            paper.pages.map((pageData) => (
              <PdfPageView
                key={`${paper.paper_id}-${pageData.page}`}
                pdfDoc={pdfDoc}
                pageData={pageData}
                zoom={zoom}
                activeMatch={activeMatch}
                highlightedTokenIndex={highlightedTokenIndex}
                onTokenHover={onTokenHover}
                onTokenLeave={onTokenLeave}
                onTokenClick={onTokenClick}
              />
            ))}
        </div>
      )}
    </main>
  )
}
