import { useState } from 'react'
import {
  Alert, Box, Button, Card, CardContent, Chip,
  MenuItem, Select, Snackbar, Stack, Switch, TextField,
  Typography, alpha,
} from '@mui/material'
import SaveIcon from '@mui/icons-material/Save'
import StorageIcon from '@mui/icons-material/Storage'
import SmartToyIcon from '@mui/icons-material/SmartToy'
import TuneIcon from '@mui/icons-material/Tune'

function SettingSection({ title, icon, children }: { title: string; icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <Card sx={{ mb: 2.5 }}>
      <CardContent sx={{ p: 2.5 }}>
        <Stack
          direction="row"
          sx={{
            alignItems: "center",
            gap: 1.5,
            mb: 2.5
          }}>
          <Box sx={{ width: 32, height: 32, borderRadius: '8px', bgcolor: alpha('#7c4dff', 0.15), display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'primary.light' }}>
            {icon}
          </Box>
          <Typography variant="subtitle1">{title}</Typography>
        </Stack>
        {children}
      </CardContent>
    </Card>
  );
}

function Row({ label, sub, children }: { label: string; sub?: string; children: React.ReactNode }) {
  return (
    <Stack
      direction="row"
      sx={{
        alignItems: "center",
        justifyContent: "space-between",
        py: 1.2,
        borderBottom: '1px solid rgba(255,255,255,0.05)',
        '&:last-child': { border: 0, pb: 0 }
      }}>
      <Box>
        <Typography variant="body2" sx={{
          fontWeight: 500
        }}>{label}</Typography>
        {sub && <Typography variant="caption" sx={{
          color: "text.secondary"
        }}>{sub}</Typography>}
      </Box>
      <Box sx={{ flexShrink: 0, ml: 2 }}>{children}</Box>
    </Stack>
  );
}

export default function Settings() {
  const [parser, setParser]         = useState('pymupdf')
  const [llm, setLlm]               = useState('ollama')
  const [ollamaUrl, setOllamaUrl]   = useState('http://localhost:11434')
  const [ollamaModel, setOllamaModel] = useState('llama3')
  const [anthropicKey, setAnthropicKey] = useState('')
  const [geminiKey, setGeminiKey]   = useState('')
  const [cacheTtl, setCacheTtl]     = useState('3600')
  const [autoEmbed, setAutoEmbed]   = useState(true)
  const [snack, setSnack]           = useState(false)

  const save = () => setSnack(true)

  return (
    <Box sx={{ p: 3, maxWidth: 760 }}>
      <Box sx={{
        mb: 3
      }}>
        <Typography variant="h4" sx={{
          fontWeight: 800
        }}>Settings</Typography>
        <Typography sx={{
          color: "text.secondary"
        }}>Configure parsers, LLM providers, and system preferences</Typography>
      </Box>

      <SettingSection title="PDF Parser" icon={<TuneIcon fontSize="small" />}>
        <Row label="Default parser" sub="Used when no parser is specified on upload">
          <Select size="small" value={parser} onChange={e => setParser(e.target.value)} sx={{ minWidth: 180 }}>
            <MenuItem value="pymupdf">PyMuPDF — fast, text-native PDFs</MenuItem>
            <MenuItem value="tesseract">Tesseract — OCR for scanned PDFs</MenuItem>
            <MenuItem value="gemini_vision" disabled>Gemini Vision (Phase 5)</MenuItem>
            <MenuItem value="llama_parse" disabled>LlamaParse (Phase 5)</MenuItem>
          </Select>
        </Row>
        <Row label="Cache parsed documents" sub="Store parsed JSON in Redis for faster reloads">
          <Switch checked={true} color="primary" />
        </Row>
        <Row label="Cache TTL" sub="Seconds before cached document expires">
          <TextField size="small" value={cacheTtl} onChange={e => setCacheTtl(e.target.value)}
            sx={{ width: 100 }} type="number" />
        </Row>
        <Row label="Auto-embed after parsing" sub="Queue a ChromaDB embedding job after each successful parse">
          <Switch checked={autoEmbed} onChange={e => setAutoEmbed(e.target.checked)} color="primary" />
        </Row>
      </SettingSection>

      <SettingSection title="AI / LLM Provider" icon={<SmartToyIcon fontSize="small" />}>
        <Row label="Default LLM" sub="Used for AI build suggestions and embeddings">
          <Select size="small" value={llm} onChange={e => setLlm(e.target.value)} sx={{ minWidth: 180 }}>
            <MenuItem value="ollama">Ollama (local)</MenuItem>
            <MenuItem value="claude">Claude (Anthropic)</MenuItem>
            <MenuItem value="gemini">Gemini (Google)</MenuItem>
            <MenuItem value="openai" disabled>OpenAI (Phase 5)</MenuItem>
          </Select>
        </Row>

        {llm === 'ollama' && <>
          <Row label="Ollama base URL" sub="URL of your local Ollama instance">
            <TextField size="small" value={ollamaUrl} onChange={e => setOllamaUrl(e.target.value)} sx={{ width: 240 }} />
          </Row>
          <Row label="Ollama model" sub="Model name (e.g. llama3, mistral)">
            <TextField size="small" value={ollamaModel} onChange={e => setOllamaModel(e.target.value)} sx={{ width: 160 }} />
          </Row>
        </>}

        {llm === 'claude' && (
          <Row label="Anthropic API key" sub="Your claude.ai API key">
            <TextField size="small" type="password" value={anthropicKey} onChange={e => setAnthropicKey(e.target.value)}
              placeholder="sk-ant-…" sx={{ width: 240 }} />
          </Row>
        )}

        {llm === 'gemini' && (
          <Row label="Gemini API key" sub="Your Google AI Studio API key">
            <TextField size="small" type="password" value={geminiKey} onChange={e => setGeminiKey(e.target.value)}
              placeholder="AIza…" sx={{ width: 240 }} />
          </Row>
        )}
      </SettingSection>

      <SettingSection title="Infrastructure" icon={<StorageIcon fontSize="small" />}>
        <Row label="Redis" sub="Task queue and document cache">
          <Chip label="Connected" size="small" sx={{ bgcolor: alpha('#4caf50', 0.15), color: '#4caf50', fontSize: 10 }} />
        </Row>
        <Row label="ChromaDB" sub="Vector store for RAG embeddings">
          <Chip label="Connected" size="small" sx={{ bgcolor: alpha('#4caf50', 0.15), color: '#4caf50', fontSize: 10 }} />
        </Row>
        <Row label="SQLite" sub="Primary application database">
          <Chip label="Connected" size="small" sx={{ bgcolor: alpha('#4caf50', 0.15), color: '#4caf50', fontSize: 10 }} />
        </Row>
      </SettingSection>

      <Button variant="contained" startIcon={<SaveIcon />} onClick={save}>Save Settings</Button>

      <Snackbar open={snack} autoHideDuration={2500} onClose={() => setSnack(false)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}>
        <Alert severity="success" onClose={() => setSnack(false)}>Settings saved</Alert>
      </Snackbar>
    </Box>
  );
}
