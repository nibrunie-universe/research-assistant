export const APP_VERSION = '0.15.0'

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
  cite_ref?: string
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

export interface ReferenceEntry {
  number: string
  text: string
  page: number
  token_index: number
}

export interface PaperSummary {
  paper_id: string
  source: string
  source_type: 'url' | 'upload' | 'sample' | string
  title: string
  num_pages: number
  variable_count: number
  function_count: number
  equation_count: number
  reference_count?: number
  version: string
  created_at: string
  updated_at: string
}

export interface PaperSection {
  id: string
  title: string
  page: number
  token_index: number
}

export interface SelectedExcerpt {
  text: string
  page: number | null
  token_index: number | null
}

export interface PaperNote {
  id: string
  content: string
  section_id: string | null
  section_title: string | null
  section_page: number | null
  section_token_index: number | null
  selected_text?: string | null
  selected_page?: number | null
  selected_token_index?: number | null
  created_at: string
  updated_at: string
}

export interface ReadingState {
  scroll_top?: number
  scroll_left?: number
  scroll_ratio?: number
  updated_at?: string
}

export interface IndexedPaper {
  paper_id: string
  version?: string
  source?: string
  source_type?: string
  title: string
  num_pages: number
  pages: PaperPage[]
  definitions: Record<string, VariableDefinition[]>
  equations: Record<string, EquationDefinition>
  sections: PaperSection[]
  references?: Record<string, ReferenceEntry>
  variable_count: number
  function_count: number
  equation_count: number
  reference_count?: number
  reading_state?: ReadingState
  pdf_url: string
  cached?: boolean
  updated_at?: string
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

export interface ActiveReferenceMatch {
  matchType: 'reference'
  hoveredToken: PaperToken
  reference: ReferenceEntry
}

export type ActiveVariableMatch = ActiveSymbolMatch | ActiveEquationMatch | ActiveReferenceMatch

export interface JumpOrigin {
  scrollTop: number
  scrollLeft: number
  page: number
  tokenIndex: number
  label: string
}

export type PanelSide = 'left' | 'right'
