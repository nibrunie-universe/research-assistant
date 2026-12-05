export const APP_VERSION = '0.3.0'

export interface PaperToken {
  index: number
  page: number
  text: string
  normalized: string
  x0: number
  y0: number
  x1: number
  y1: number
  is_math_font: boolean
  eq_ref?: string
}

export interface PaperPage {
  page: number
  width: number
  height: number
  tokens: PaperToken[]
}

export interface VariableDefinition {
  symbol: string
  definition: string
  context: string
  page: number
  token_index: number
  require_math_context: boolean
  kind?: 'variable' | 'function'
  signature?: string
  formula?: string
  equation_number?: string
}

export interface EquationDefinition {
  number: string
  formula: string
  page: number
  token_index: number
  context: string
}

export interface IndexedPaper {
  paper_id: string
  version?: string
  title: string
  num_pages: number
  pages: PaperPage[]
  definitions: Record<string, VariableDefinition[]>
  equations: Record<string, EquationDefinition>
  variable_count: number
  function_count: number
  equation_count: number
  pdf_url: string
}

export interface ActiveSymbolMatch {
  matchType: 'variable' | 'function'
  symbol: string
  hoveredToken: PaperToken
  primary: VariableDefinition
  formulaEntry?: VariableDefinition
  additional: VariableDefinition[]
}

export interface ActiveEquationMatch {
  matchType: 'equation'
  hoveredToken: PaperToken
  equation: EquationDefinition
}

export type ActiveVariableMatch = ActiveSymbolMatch | ActiveEquationMatch

export interface JumpOrigin {
  scrollTop: number
  scrollLeft: number
  page: number
  tokenIndex: number
  label: string
}

export type PanelSide = 'left' | 'right'
