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
 * Side panel displaying the definition of a hovered previously-defined
 * variable, function, or equation. When `activeMatch` is null, the panel
 * intentionally displays nothing.
 */
export const SidePanel: React.FC<SidePanelProps> = ({ side, activeMatch }) => {
  if (!activeMatch) {
    return (
      <aside
        className={`side-panel side-panel-${side}`}
        aria-label="Definition panel"
        data-testid="side-panel"
        data-side={side}
      />
    )
  }

  if (activeMatch.matchType === 'equation') {
    const { equation } = activeMatch
    return (
      <aside
        className={`side-panel side-panel-${side}`}
        aria-label="Definition panel"
        data-testid="side-panel"
        data-side={side}
      >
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
      </aside>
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
    <aside
      className={`side-panel side-panel-${side}`}
      aria-label="Definition panel"
      data-testid="side-panel"
      data-side={side}
    >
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
    </aside>
  )
}
