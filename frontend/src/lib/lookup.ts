import type { ActiveVariableMatch, PaperToken, VariableDefinition } from '../types'

/**
 * Look up a previously defined variable for the hovered token.
 *
 * Returns a match ONLY if:
 * 1. The token matches an indexed variable symbol (exact or base symbol of a subscript),
 * 2. There is at least one definition strictly BEFORE this token in the paper
 *    (`def.token_index < token.index`), and
 * 3. If the symbol is ambiguous in English prose (e.g. "a", "I"), the hovered
 *    token is rendered in a math/italic font.
 */
export function lookupPriorDefinition(
  token: PaperToken,
  definitions: Record<string, VariableDefinition[]>,
): ActiveVariableMatch | null {
  const candidates: string[] = [token.normalized]
  // Fallback: if hovering a subscripted token like x_i that wasn't separately defined,
  // check if its base symbol x was defined previously.
  if (token.normalized.includes('_')) {
    const base = token.normalized.split('_')[0]
    if (base) candidates.push(base)
  }

  for (const sym of candidates) {
    const entries = definitions[sym]
    if (!entries || entries.length === 0) continue

    // Strictly prior definitions in reading order
    const prior = entries.filter((d) => {
      if (d.token_index >= token.index) return false
      if (d.require_math_context && !token.is_math_font) return false
      return true
    })

    if (prior.length > 0) {
      // Earliest prior definition is typically the canonical introduction
      const primary = prior[0]
      const seen = new Set<string>([primary.definition.toLowerCase()])
      const additional: VariableDefinition[] = []
      for (const entry of prior.slice(1)) {
        const key = entry.definition.toLowerCase()
        if (!seen.has(key)) {
          seen.add(key)
          additional.push(entry)
        }
      }
      return {
        symbol: sym,
        hoveredToken: token,
        primary,
        additional: additional.slice(0, 2),
      }
    }
  }

  return null
}
