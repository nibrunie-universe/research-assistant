import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Header } from './components/Header'
import { PdfViewer } from './components/PdfViewer'
import { SidePanel } from './components/SidePanel'
import { lookupPriorDefinition } from './lib/lookup'
import type {
  ActiveVariableMatch,
  IndexedPaper,
  JumpOrigin,
  PanelSide,
  PaperNote,
  PaperSummary,
  PaperToken,
  SelectedExcerpt,
} from './types'

export const App: React.FC = () => {
  const [paper, setPaper] = useState<IndexedPaper | null>(null)
  const [library, setLibrary] = useState<PaperSummary[]>([])
  const [notes, setNotes] = useState<PaperNote[]>([])
  const [selectedExcerpt, setSelectedExcerpt] = useState<SelectedExcerpt | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [zoom, setZoom] = useState(1.25)
  const [panelSide, setPanelSide] = useState<PanelSide>('right')
  const [activeMatch, setActiveMatch] = useState<ActiveVariableMatch | null>(null)
  const [jumpHistory, setJumpHistory] = useState<JumpOrigin[]>([])
  const [highlightedTokenIndex, setHighlightedTokenIndex] = useState<number | null>(null)

  const mainFrameRef = useRef<HTMLElement | null>(null)
  const highlightTimerRef = useRef<number | null>(null)

  const fetchLibrary = useCallback(async () => {
    try {
      const res = await fetch('/api/papers')
      if (!res.ok) return
      const data = await res.json()
      if (Array.isArray(data.papers)) {
        setLibrary(data.papers)
      }
    } catch {
      // Ignore transient network errors
    }
  }, [])

  useEffect(() => {
    fetchLibrary()
  }, [fetchLibrary])

  // Load persisted notes from SQLite whenever the active paper changes
  useEffect(() => {
    if (!paper?.paper_id) {
      setNotes([])
      return
    }
    let cancelled = false
    fetch(`/api/papers/${paper.paper_id}/notes`)
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!cancelled && data && Array.isArray(data.notes)) {
          setNotes(data.notes)
        }
      })
      .catch(() => {
        if (!cancelled) setNotes([])
      })
    return () => {
      cancelled = true
    }
  }, [paper?.paper_id])

  const handleSaveNotes = useCallback(
    async (nextNotes: PaperNote[]) => {
      if (!paper) return
      setNotes(nextNotes)
      try {
        const res = await fetch(`/api/papers/${paper.paper_id}/notes`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ notes: nextNotes }),
        })
        if (!res.ok) {
          const body = await res.json().catch(() => ({}))
          throw new Error(body.detail || `Could not save notes (${res.status})`)
        }
        const saved = await res.json()
        if (Array.isArray(saved.notes)) {
          setNotes(saved.notes)
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to save notes.')
      }
    },
    [paper],
  )

  const handleExportNotes = useCallback(() => {
    if (!paper) return
    window.location.href = `/api/papers/${paper.paper_id}/notes/export`
  }, [paper])

  const handleImportNotes = useCallback(
    async (file: File) => {
      if (!paper) return
      setError(null)
      try {
        const formData = new FormData()
        formData.append('file', file)
        const res = await fetch(`/api/papers/${paper.paper_id}/notes/import`, {
          method: 'POST',
          body: formData,
        })
        if (!res.ok) {
          const body = await res.json().catch(() => ({}))
          throw new Error(body.detail || `Could not import notes (${res.status})`)
        }
        const imported = await res.json()
        if (Array.isArray(imported.notes)) {
          setNotes(imported.notes)
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to import notes JSON.')
      }
    },
    [paper],
  )

  const flashTokenHighlight = useCallback((tokenIndex: number) => {
    if (highlightTimerRef.current !== null) {
      window.clearTimeout(highlightTimerRef.current)
    }
    setHighlightedTokenIndex(tokenIndex)
    highlightTimerRef.current = window.setTimeout(() => {
      setHighlightedTokenIndex(null)
      highlightTimerRef.current = null
    }, 2200)
  }, [])

  const handleJumpToSection = useCallback(
    (tokenIndex: number, page: number, label: string) => {
      const container = mainFrameRef.current
      if (!container) return
      const origin: JumpOrigin = {
        scrollTop: container.scrollTop,
        scrollLeft: container.scrollLeft,
        page,
        tokenIndex,
        label,
      }
      setJumpHistory((prev) => [...prev.slice(-19), origin])
      const targetEl =
        container.querySelector<HTMLElement>(`[data-token-index="${tokenIndex}"]`) ||
        container.querySelector<HTMLElement>(`[data-page-number="${page}"]`)
      if (targetEl) {
        targetEl.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' })
      }
      flashTokenHighlight(tokenIndex)
    },
    [flashTokenHighlight],
  )

  useEffect(() => {
    return () => {
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current)
      }
    }
  }, [])

  const resetNavigationState = useCallback(() => {
    setActiveMatch(null)
    setJumpHistory([])
    setHighlightedTokenIndex(null)
    setSelectedExcerpt(null)
  }, [])

  // Capture text selected in the main PDF frame so the next note links directly to it
  useEffect(() => {
    const captureSelection = () => {
      const container = mainFrameRef.current
      if (!container || !paper) return
      const sel = window.getSelection()
      if (!sel || sel.isCollapsed) return
      const anchorNode = sel.anchorNode
      const focusNode = sel.focusNode
      if (!anchorNode || !container.contains(anchorNode)) return
      if (focusNode && !container.contains(focusNode)) return

      const rawText = sel.toString().replace(/\s+/g, ' ').trim()
      if (!rawText) return
      const clipped = rawText.length > 500 ? `${rawText.slice(0, 500).trimEnd()}…` : rawText

      const startNode = sel.rangeCount > 0 ? sel.getRangeAt(0).startContainer : anchorNode
      const startEl =
        startNode.nodeType === Node.ELEMENT_NODE
          ? (startNode as HTMLElement)
          : startNode.parentElement

      const tokenEl = startEl?.closest<HTMLElement>('[data-token-index]')
      const pageEl = startEl?.closest<HTMLElement>('[data-page-number]')
      const tokenIdx = tokenEl?.dataset.tokenIndex ? Number(tokenEl.dataset.tokenIndex) : null
      const pageNum = pageEl?.dataset.pageNumber ? Number(pageEl.dataset.pageNumber) : null

      setSelectedExcerpt({
        text: clipped,
        page: Number.isFinite(pageNum) ? pageNum : null,
        token_index: Number.isFinite(tokenIdx) ? tokenIdx : null,
      })
    }

    const container = mainFrameRef.current
    if (!container) return
    container.addEventListener('mouseup', captureSelection)
    container.addEventListener('keyup', captureSelection)
    return () => {
      container.removeEventListener('mouseup', captureSelection)
      container.removeEventListener('keyup', captureSelection)
    }
  }, [paper])

  const handleUploadFile = useCallback(
    async (file: File) => {
      setLoading(true)
      setError(null)
      resetNavigationState()
      try {
        const formData = new FormData()
        formData.append('file', file)
        const res = await fetch('/api/papers/upload', {
          method: 'POST',
          body: formData,
        })
        if (!res.ok) {
          const body = await res.json().catch(() => ({}))
          throw new Error(body.detail || `Upload failed (${res.status})`)
        }
        const data: IndexedPaper = await res.json()
        setPaper(data)
        fetchLibrary()
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to upload PDF.')
      } finally {
        setLoading(false)
      }
    },
    [resetNavigationState, fetchLibrary],
  )

  const handleLoadUrl = useCallback(
    async (url: string) => {
      setLoading(true)
      setError(null)
      resetNavigationState()
      try {
        const res = await fetch('/api/papers/from-url', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ url }),
        })
        if (!res.ok) {
          const body = await res.json().catch(() => ({}))
          throw new Error(body.detail || `Could not load paper from URL (${res.status})`)
        }
        const data: IndexedPaper = await res.json()
        setPaper(data)
        fetchLibrary()
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to fetch PDF from URL.')
      } finally {
        setLoading(false)
      }
    },
    [resetNavigationState, fetchLibrary],
  )

  const handleLoadSample = useCallback(async () => {
    setLoading(true)
    setError(null)
    resetNavigationState()
    try {
      const res = await fetch('/api/papers/sample', { method: 'POST' })
      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        throw new Error(body.detail || `Could not load sample paper (${res.status})`)
      }
      const data: IndexedPaper = await res.json()
      setPaper(data)
      fetchLibrary()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load sample paper.')
    } finally {
      setLoading(false)
    }
  }, [resetNavigationState, fetchLibrary])

  const handleSelectPaper = useCallback(
    async (paperId: string) => {
      setLoading(true)
      setError(null)
      resetNavigationState()
      try {
        const res = await fetch(`/api/papers/${paperId}`)
        if (!res.ok) {
          const body = await res.json().catch(() => ({}))
          throw new Error(body.detail || `Could not load paper (${res.status})`)
        }
        const data: IndexedPaper = await res.json()
        setPaper(data)
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load stored paper.')
      } finally {
        setLoading(false)
      }
    },
    [resetNavigationState],
  )

  const handleRenamePaper = useCallback(
    async (paperId: string, newTitle: string) => {
      setError(null)
      try {
        const res = await fetch(`/api/papers/${paperId}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: newTitle }),
        })
        if (!res.ok) {
          const body = await res.json().catch(() => ({}))
          throw new Error(body.detail || `Rename failed (${res.status})`)
        }
        const updated: IndexedPaper = await res.json()
        setPaper((prev) => (prev && prev.paper_id === paperId ? { ...prev, title: updated.title } : prev))
        fetchLibrary()
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to rename paper.')
      }
    },
    [fetchLibrary],
  )

  const handleReparse = useCallback(async () => {
    if (!paper) return
    setLoading(true)
    setError(null)
    resetNavigationState()
    try {
      const res = await fetch(`/api/papers/${paper.paper_id}/reparse`, {
        method: 'POST',
      })
      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        throw new Error(body.detail || `Reparse failed (${res.status})`)
      }
      const data: IndexedPaper = await res.json()
      setPaper(data)
      fetchLibrary()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reparse paper.')
    } finally {
      setLoading(false)
    }
  }, [paper, resetNavigationState, fetchLibrary])

  const handleImportAnnotations = useCallback(
    async (file: File) => {
      if (!paper) return
      setLoading(true)
      setError(null)
      setActiveMatch(null)
      try {
        const formData = new FormData()
        formData.append('file', file)
        const res = await fetch(`/api/papers/${paper.paper_id}/annotations/import`, {
          method: 'POST',
          body: formData,
        })
        if (!res.ok) {
          const body = await res.json().catch(() => ({}))
          throw new Error(body.detail || `Import failed (${res.status})`)
        }
        const data: IndexedPaper = await res.json()
        setPaper(data)
        fetchLibrary()
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to import annotations JSON.')
      } finally {
        setLoading(false)
      }
    },
    [paper, fetchLibrary],
  )

  const handleExportAnnotations = useCallback(() => {
    if (!paper) return
    window.location.href = `/api/papers/${paper.paper_id}/annotations`
  }, [paper])

  const handleTokenHover = useCallback(
    (token: PaperToken) => {
      if (!paper) return
      const match = lookupPriorDefinition(
        token,
        paper.definitions,
        paper.equations,
        paper.references,
      )
      setActiveMatch(match)
    },
    [paper],
  )

  const handleTokenLeave = useCallback(() => {
    setActiveMatch(null)
  }, [])

  const handleTokenClick = useCallback(
    (token: PaperToken) => {
      if (!paper) return
      const match = lookupPriorDefinition(
        token,
        paper.definitions,
        paper.equations,
        paper.references,
      )
      if (!match) return

      const container = mainFrameRef.current
      if (!container) return

      const targetTokenIndex =
        match.matchType === 'reference'
          ? match.reference.token_index
          : match.matchType === 'equation'
            ? match.equation.token_index
            : match.primary.token_index
      const targetPage =
        match.matchType === 'reference'
          ? match.reference.page
          : match.matchType === 'equation'
            ? match.equation.page
            : match.primary.page
      const label =
        match.matchType === 'reference'
          ? `Ref. [${match.reference.number}]`
          : match.matchType === 'equation'
            ? `Eq. (${match.equation.number})`
            : match.symbol

      const origin: JumpOrigin = {
        scrollTop: container.scrollTop,
        scrollLeft: container.scrollLeft,
        page: token.page,
        tokenIndex: token.index,
        label,
      }
      setJumpHistory((prev) => [...prev.slice(-19), origin])

      const targetEl =
        container.querySelector<HTMLElement>(`[data-token-index="${targetTokenIndex}"]`) ||
        container.querySelector<HTMLElement>(`[data-page-number="${targetPage}"]`)

      if (targetEl) {
        targetEl.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' })
      }
      flashTokenHighlight(targetTokenIndex)
    },
    [paper, flashTokenHighlight],
  )

  const handleJumpBack = useCallback(() => {
    setJumpHistory((prev) => {
      if (prev.length === 0) return prev
      const origin = prev[prev.length - 1]
      const container = mainFrameRef.current
      if (container) {
        container.scrollTo({
          top: origin.scrollTop,
          left: origin.scrollLeft,
          behavior: 'smooth',
        })
      }
      flashTokenHighlight(origin.tokenIndex)
      return prev.slice(0, -1)
    })
  }, [flashTokenHighlight])

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (jumpHistory.length === 0) return
      const target = e.target as HTMLElement | null
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.isContentEditable)
      ) {
        return
      }

      const isAltLeft = e.altKey && !e.metaKey && !e.ctrlKey && e.key === 'ArrowLeft'
      const isBracketBack = (e.metaKey || e.ctrlKey) && !e.altKey && e.key === '['

      if (isAltLeft || isBracketBack) {
        e.preventDefault()
        handleJumpBack()
      }
    }

    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [jumpHistory.length, handleJumpBack])

  return (
    <div className="app-shell">
      <Header
        paper={paper}
        library={library}
        loading={loading}
        zoom={zoom}
        panelSide={panelSide}
        jumpHistory={jumpHistory}
        onUploadFile={handleUploadFile}
        onLoadUrl={handleLoadUrl}
        onLoadSample={handleLoadSample}
        onSelectPaper={handleSelectPaper}
        onRenamePaper={handleRenamePaper}
        onZoomChange={setZoom}
        onPanelSideChange={setPanelSide}
        onJumpBack={handleJumpBack}
      />

      <div className={`workspace workspace-panel-${panelSide}`}>
        {panelSide === 'left' && (
          <SidePanel
            side="left"
            paper={paper}
            activeMatch={activeMatch}
            notes={notes}
            selectedExcerpt={selectedExcerpt}
            onClearSelectedExcerpt={() => setSelectedExcerpt(null)}
            onSaveNotes={handleSaveNotes}
            onExportNotes={handleExportNotes}
            onImportNotes={handleImportNotes}
            onJumpToSection={handleJumpToSection}
          />
        )}

        <PdfViewer
          paper={paper}
          loading={loading}
          error={error}
          zoom={zoom}
          activeMatch={activeMatch}
          highlightedTokenIndex={highlightedTokenIndex}
          mainFrameRef={mainFrameRef}
          onTokenHover={handleTokenHover}
          onTokenLeave={handleTokenLeave}
          onTokenClick={handleTokenClick}
          onDropFile={handleUploadFile}
          onLoadSample={handleLoadSample}
          onReparse={handleReparse}
          onRenamePaper={handleRenamePaper}
          onImportAnnotations={handleImportAnnotations}
          onExportAnnotations={handleExportAnnotations}
        />

        {panelSide === 'right' && (
          <SidePanel
            side="right"
            paper={paper}
            activeMatch={activeMatch}
            notes={notes}
            selectedExcerpt={selectedExcerpt}
            onClearSelectedExcerpt={() => setSelectedExcerpt(null)}
            onSaveNotes={handleSaveNotes}
            onExportNotes={handleExportNotes}
            onImportNotes={handleImportNotes}
            onJumpToSection={handleJumpToSection}
          />
        )}
      </div>
    </div>
  )
}

export default App
