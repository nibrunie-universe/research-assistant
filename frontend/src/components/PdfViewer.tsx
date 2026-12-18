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
  const restoredPaperIdRef = useRef<string | null>(null)
  const isRestoringScrollRef = useRef(false)
  const latestScrollRef = useRef<{
    paperId: string
    scrollTop: number
    scrollLeft: number
    scrollRatio: number
  } | null>(null)

  useEffect(() => {
    setEditingTitle(false)
    restoredPaperIdRef.current = null
  }, [paper?.paper_id])

  // Restore last scroll position once the PDF pages are mounted for the active paper
  useEffect(() => {
    if (!paper || !pdfDoc || pdfLoading) return
    if (restoredPaperIdRef.current === paper.paper_id) return
    const container = mainFrameRef.current
    if (!container) return

    restoredPaperIdRef.current = paper.paper_id

    let savedTop: number | undefined = paper.reading_state?.scroll_top
    let savedLeft: number | undefined = paper.reading_state?.scroll_left
    let savedRatio: number | undefined = paper.reading_state?.scroll_ratio

    // Fallback to localStorage if backend reading_state is empty
    if (typeof savedTop !== 'number') {
      try {
        const raw = window.localStorage.getItem(`ra:scroll:${paper.paper_id}`)
        if (raw) {
          const parsed = JSON.parse(raw)
          if (typeof parsed.scroll_top === 'number') savedTop = parsed.scroll_top
          if (typeof parsed.scroll_left === 'number') savedLeft = parsed.scroll_left
          if (typeof parsed.scroll_ratio === 'number') savedRatio = parsed.scroll_ratio
        }
      } catch {
        // ignore storage errors
      }
    }

    const frameId = window.requestAnimationFrame(() => {
      const el = mainFrameRef.current
      if (!el) return
      isRestoringScrollRef.current = true
      const maxScroll = Math.max(0, el.scrollHeight - el.clientHeight)
      let targetTop = 0
      if (typeof savedTop === 'number' && savedTop > 0) {
        targetTop = Math.min(savedTop, maxScroll)
      } else if (typeof savedRatio === 'number' && savedRatio > 0 && maxScroll > 0) {
        targetTop = Math.round(savedRatio * maxScroll)
      }
      const targetLeft = typeof savedLeft === 'number' && savedLeft > 0 ? savedLeft : 0
      el.scrollTo({ top: targetTop, left: targetLeft, behavior: 'auto' })
      window.setTimeout(() => {
        isRestoringScrollRef.current = false
      }, 100)
    })

    return () => window.cancelAnimationFrame(frameId)
  }, [paper, pdfDoc, pdfLoading, mainFrameRef])

  // Record main-frame scroll position (debounced + immediate flush on switch/unload)
  useEffect(() => {
    const el = mainFrameRef.current
    if (!el || !paper) return
    const paperId = paper.paper_id
    let timer: number | null = null

    const persistScroll = (
      top: number,
      left: number,
      ratio: number,
      keepalive = false,
    ) => {
      const payload = {
        scroll_top: Math.round(top),
        scroll_left: Math.round(left),
        scroll_ratio: Number(ratio.toFixed(5)),
      }
      try {
        window.localStorage.setItem(`ra:scroll:${paperId}`, JSON.stringify(payload))
      } catch {
        // ignore storage quota errors
      }
      fetch(`/api/papers/${paperId}/scroll`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        keepalive,
      }).catch(() => {
        // ignore transient network errors
      })
    }

    const onScroll = () => {
      if (isRestoringScrollRef.current) return
      const maxScroll = Math.max(0, el.scrollHeight - el.clientHeight)
      const ratio = maxScroll > 0 ? el.scrollTop / maxScroll : 0
      latestScrollRef.current = {
        paperId,
        scrollTop: el.scrollTop,
        scrollLeft: el.scrollLeft,
        scrollRatio: ratio,
      }
      if (timer !== null) window.clearTimeout(timer)
      timer = window.setTimeout(() => {
        timer = null
        persistScroll(el.scrollTop, el.scrollLeft, ratio, false)
      }, 300)
    }

    const onBeforeUnload = () => {
      const latest = latestScrollRef.current
      if (latest && latest.paperId === paperId) {
        persistScroll(latest.scrollTop, latest.scrollLeft, latest.scrollRatio, true)
      }
    }

    el.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('beforeunload', onBeforeUnload)

    return () => {
      el.removeEventListener('scroll', onScroll)
      window.removeEventListener('beforeunload', onBeforeUnload)
      if (timer !== null) {
        window.clearTimeout(timer)
      }
      const latest = latestScrollRef.current
      if (latest && latest.paperId === paperId) {
        persistScroll(latest.scrollTop, latest.scrollLeft, latest.scrollRatio, true)
      }
    }
  }, [paper, mainFrameRef])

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
