import type {
  ActiveVariableMatch,
  EquationDefinition,
  PaperToken,
  ReferenceEntry,
  VariableDefinition,
} from '../types'

/**
 * Look up a bibliographic reference, previously defined equation, function,
 * or variable for the hovered token.
 *
 * - Bibliographic references (`[n]`) resolve from the paper's References section
 *   anywhere in the body (except on the reference label itself).
 * - Equations, functions, and variables resolve ONLY when defined strictly BEFORE
 *   the hovered token in reading order (`def.token_index < token.index`).
 */
export function lookupPriorDefinition(
  token: PaperToken,
  definitions: Record<string, VariableDefinition[]>,
  equations: Record<string, EquationDefinition> = {},
  references: Record<string, ReferenceEntry> = {},
): ActiveVariableMatch | null {
  // 1. Check bibliographic citation reference (e.g. hovering "3" in "[3]" or "[1, 3]")
  if (token.cite_ref) {
    const ref = references[token.cite_ref]
    if (ref && Math.abs(token.index - ref.token_index) > 1) {
      return {
        matchType: 'reference',
        hoveredToken: token,
        reference: ref,
      }
    }
  }

  // 2. Check equation reference (e.g., hovering "Eq." or "2" in "Eq. (2)" or "(1.2)")
  if (token.eq_ref) {
    const eq = equations[token.eq_ref]
    if (eq && eq.token_index < token.index) {
      return {
        matchType: 'equation',
        hoveredToken: token,
        equation: eq,
      }
    }
  }

  // 3. Check variables and functions (exact symbol, then base symbol of subscript)
  const candidates: string[] = [token.normalized]
  if (token.normalized.includes('_')) {
    const base = token.normalized.split('_')[0]
    if (base) candidates.push(base)
  }

  for (const sym of candidates) {
    const entries = definitions[sym]
    if (!entries || entries.length === 0) continue

    const prior = entries.filter((d) => {
      if (d.token_index >= token.index) return false
      if (d.require_math_context && !token.is_math_font) return false
      return true
    })

    if (prior.length > 0) {
      const funcEntry = prior.find((d) => d.kind === 'function')
      const primary = prior[0]
      const isFunction = Boolean(funcEntry)

      const seen = new Set<string>([primary.definition.toLowerCase()])
      if (funcEntry?.formula) seen.add(funcEntry.formula.toLowerCase())

      const additional: VariableDefinition[] = []
      for (const entry of prior) {
        if (entry === primary || entry === funcEntry) continue
        const key = entry.definition.toLowerCase()
        if (!seen.has(key)) {
          seen.add(key)
          additional.push(entry)
        }
      }

      return {
        matchType: isFunction ? 'function' : 'variable',
        symbol: sym,
        hoveredToken: token,
        primary,
        formulaEntry: funcEntry,
        additional: additional.slice(0, 2),
      }
    }
  }

  return null
}
