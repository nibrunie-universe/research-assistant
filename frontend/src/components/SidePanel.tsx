import React from 'react'
import type { ActiveVariableMatch, PanelSide } from '../types'

interface SidePanelProps {
  side: PanelSide
  activeMatch: ActiveVariableMatch | null
}

function renderSymbol(symbol: string): React.ReactNode {
  const underscoreIdx = symbol.indexOf('_')
  if (underscoreIdx > 0 && underscoreIdx < symbol.length - 1) {
    const base = symbol.slice(0, underscoreIdx)
    const sub = symbol.slice(underscoreIdx + 1)
    return (
      <>
        {base}
        <sub>{sub}</sub>
      </>
    )
  }
  return symbol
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

/**
 * Side panel displaying the definition of a hovered previously-defined variable.
 * When `activeMatch` is null (not hovering a variable, or hovering a variable
 * before its definition), the panel intentionally displays nothing.
 */
export const SidePanel: React.FC<SidePanelProps> = ({ side, activeMatch }) => {
  return (
    <aside
      className={`side-panel side-panel-${side}`}
      aria-label="Variable definition panel"
      data-testid="side-panel"
      data-side={side}
    >
      {activeMatch ? (
        <div className="definition-card" data-testid="definition-card">
          <div className="def-header">
            <span className="def-symbol" data-testid="def-symbol">
              {renderSymbol(activeMatch.symbol)}
            </span>
            <span className="def-page-badge">
              Defined on page {activeMatch.primary.page}
            </span>
          </div>

          <div className="def-meaning" data-testid="def-meaning">
            {activeMatch.primary.definition}
          </div>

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
      ) : null}
    </aside>
  )
}
