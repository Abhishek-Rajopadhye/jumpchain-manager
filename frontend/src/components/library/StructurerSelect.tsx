import { Box, MenuItem, Select, Typography } from '@mui/material'

const STRUCTURER_HELP: Record<string, string> = {
  auto: "Uses the PDF's own formatting (bold titles, headings) when it has any, otherwise plain-text rules. Never calls an AI model.",
  layout: "Formatting only: fast, free and repeatable. Needs a text PDF with the PyMuPDF parser.",
  heuristic: "Plain-text rules for documents written like “[100 CP] Name”.",
  llm: 'An AI model reads the text and picks out the options. Use it for scanned PDFs or odd layouts. Slower; uses the AI provider chosen below.',
  vision: 'A vision model looks at each page image and reads the options off it. Use it for documents made of pictures (image files, or PDFs with no text). Needs a provider with an API key or a local vision model; slower and costs a few calls per page.',
}

const PROVIDER_HELP = 'Default uses LLM_PLUGIN from the server settings. Gemini and Claude need their API key; Ollama needs a vision model for AI vision.'

export default function StructurerSelect({ value, onChange, llm, onLlmChange }: {
  value: string; onChange: (v: string) => void; llm?: string; onLlmChange?: (v: string) => void
}) {
  return (
    <Box>
      <Typography variant="caption" sx={{ color: 'text.secondary', mb: 0.5, display: 'block' }}>
        How to find the individual options
      </Typography>
      <Select size="small" fullWidth value={value} onChange={e => onChange(e.target.value)} inputProps={{ 'aria-label': 'Structuring' }}>
        <MenuItem value="auto">Auto (recommended)</MenuItem>
        <MenuItem value="layout">Layout / formatting</MenuItem>
        <MenuItem value="heuristic">Plain-text rules</MenuItem>
        <MenuItem value="llm">AI model (LLM)</MenuItem>
        <MenuItem value="vision">AI vision (images)</MenuItem>
      </Select>
      <Typography variant="caption" sx={{ color: 'text.secondary', mt: 0.5, display: 'block' }}>
        {STRUCTURER_HELP[value]}
      </Typography>
      {(value === 'llm' || value === 'vision') && onLlmChange && (
        <Box sx={{ mt: 1.5 }}>
          <Typography variant="caption" sx={{ color: 'text.secondary', mb: 0.5, display: 'block' }}>AI provider</Typography>
          <Select size="small" fullWidth value={llm ?? ''} onChange={e => onLlmChange(e.target.value)} displayEmpty
            inputProps={{ 'aria-label': 'AI provider' }}>
            <MenuItem value="">Default (server setting)</MenuItem>
            <MenuItem value="gemini">Gemini</MenuItem>
            <MenuItem value="claude">Claude</MenuItem>
            <MenuItem value="ollama">Ollama (local)</MenuItem>
          </Select>
          <Typography variant="caption" sx={{ color: 'text.secondary', mt: 0.5, display: 'block' }}>{PROVIDER_HELP}</Typography>
        </Box>
      )}
    </Box>
  )
}
