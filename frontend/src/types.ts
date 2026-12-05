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
}

export interface IndexedPaper {
  paper_id: string
  title: string
  num_pages: number
  pages: PaperPage[]
  definitions: Record<string, VariableDefinition[]>
  variable_count: number
  pdf_url: string
}

export interface ActiveVariableMatch {
  symbol: string
  hoveredToken: PaperToken
  primary: VariableDefinition
  additional: VariableDefinition[]
}

export type PanelSide = 'left' | 'right'
