import React, { useCallback, useState } from 'react'
import { Header } from './components/Header'
import { PdfViewer } from './components/PdfViewer'
import { SidePanel } from './components/SidePanel'
import { lookupPriorDefinition } from './lib/lookup'
import type { ActiveVariableMatch, IndexedPaper, PanelSide, PaperToken } from './types'

export const App: React.FC = () => {
  const [paper, setPaper] = useState<IndexedPaper | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [zoom, setZoom] = useState(1.25)
  const [panelSide, setPanelSide] = useState<PanelSide>('right')
  const [activeMatch, setActiveMatch] = useState<ActiveVariableMatch | null>(null)

  const handleUploadFile = useCallback(async (file: File) => {
    setLoading(true)
    setError(null)
    setActiveMatch(null)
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
  }, [])

  const handleLoadUrl = useCallback(async (url: string) => {
    setLoading(true)
    setError(null)
    setActiveMatch(null)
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
  }, [])

  const handleLoadSample = useCallback(async () => {
    setLoading(true)
    setError(null)
    setActiveMatch(null)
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
  }, [])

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

  return (
    <div className="app-shell">
      <Header
        paper={paper}
        loading={loading}
        zoom={zoom}
        panelSide={panelSide}
        onUploadFile={handleUploadFile}
        onLoadUrl={handleLoadUrl}
        onLoadSample={handleLoadSample}
        onZoomChange={setZoom}
        onPanelSideChange={setPanelSide}
      />

      <div className={`workspace workspace-panel-${panelSide}`}>
        {panelSide === 'left' && <SidePanel side="left" activeMatch={activeMatch} />}

        <PdfViewer
          paper={paper}
          loading={loading}
          error={error}
          zoom={zoom}
          activeMatch={activeMatch}
          onTokenHover={handleTokenHover}
          onTokenLeave={handleTokenLeave}
          onDropFile={handleUploadFile}
          onLoadSample={handleLoadSample}
        />

        {panelSide === 'right' && <SidePanel side="right" activeMatch={activeMatch} />}
      </div>
    </div>
  )
}

export default App
