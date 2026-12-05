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
  PaperToken,
} from './types'

export const App: React.FC = () => {
  const [paper, setPaper] = useState<IndexedPaper | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [zoom, setZoom] = useState(1.25)
  const [panelSide, setPanelSide] = useState<PanelSide>('right')
  const [activeMatch, setActiveMatch] = useState<ActiveVariableMatch | null>(null)
  const [jumpHistory, setJumpHistory] = useState<JumpOrigin[]>([])
  const [highlightedTokenIndex, setHighlightedTokenIndex] = useState<number | null>(null)

  const mainFrameRef = useRef<HTMLElement | null>(null)
  const highlightTimerRef = useRef<number | null>(null)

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
  }, [])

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
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to upload PDF.')
      } finally {
        setLoading(false)
      }
    },
    [resetNavigationState],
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
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to fetch PDF from URL.')
      } finally {
        setLoading(false)
      }
    },
    [resetNavigationState],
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
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load sample paper.')
    } finally {
      setLoading(false)
    }
  }, [resetNavigationState])

  const handleTokenHover = useCallback(
    (token: PaperToken) => {
      if (!paper) return
      const match = lookupPriorDefinition(token, paper.definitions, paper.equations)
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
      const match = lookupPriorDefinition(token, paper.definitions, paper.equations)
      if (!match) return

      const container = mainFrameRef.current
      if (!container) return

      const targetTokenIndex =
        match.matchType === 'equation'
          ? match.equation.token_index
          : match.primary.token_index
      const targetPage =
        match.matchType === 'equation' ? match.equation.page : match.primary.page
      const label =
        match.matchType === 'equation'
          ? `Eq. (${match.equation.number})`
          : match.symbol

      // Push current scroll & token position so user can jump back
      const origin: JumpOrigin = {
        scrollTop: container.scrollTop,
        scrollLeft: container.scrollLeft,
        page: token.page,
        tokenIndex: token.index,
        label,
      }
      setJumpHistory((prev) => [...prev.slice(-19), origin])

      // Scroll smoothly to the definition token (fallback to target page container)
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

  // Keyboard shortcuts to jump back: Alt+ArrowLeft (⌥←) or Cmd+[ / Ctrl+[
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
        loading={loading}
        zoom={zoom}
        panelSide={panelSide}
        jumpHistory={jumpHistory}
        onUploadFile={handleUploadFile}
        onLoadUrl={handleLoadUrl}
        onLoadSample={handleLoadSample}
        onZoomChange={setZoom}
        onPanelSideChange={setPanelSide}
        onJumpBack={handleJumpBack}
      />

      <div className={`workspace workspace-panel-${panelSide}`}>
        {panelSide === 'left' && <SidePanel side="left" activeMatch={activeMatch} />}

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
        />

        {panelSide === 'right' && <SidePanel side="right" activeMatch={activeMatch} />}
      </div>
    </div>
  )
}

export default App
