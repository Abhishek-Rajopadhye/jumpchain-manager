import { useCallback, useEffect, useState } from 'react'
import { Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Stack, Typography, alpha } from '@mui/material'
import RefreshIcon from '@mui/icons-material/Refresh'
import StorageIcon from '@mui/icons-material/Storage'
import SmartToyIcon from '@mui/icons-material/SmartToy'
import TuneIcon from '@mui/icons-material/Tune'
import { errorMessage } from '../api/client'
import { SystemStatus, systemApi } from '../api/jumpApi'
import { brand, signal } from '../tokens'

function SettingSection({ title, icon, children }: { title: string; icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <Card sx={{ mb: 2.5 }}>
      <CardContent sx={{ p: 2.5 }}>
        <Stack direction="row" sx={{ alignItems: 'center', gap: 1.5, mb: 2 }}>
          <Box sx={{ width: 32, height: 32, borderRadius: '8px', bgcolor: alpha(brand.primary, 0.15), display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'primary.light' }}>
            {icon}
          </Box>
          <Typography variant="subtitle1">{title}</Typography>
        </Stack>
        {children}
      </CardContent>
    </Card>
  )
}

function Row({ label, sub, children }: { label: string; sub?: string; children: React.ReactNode }) {
  return (
    <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between', gap: 2, py: 1.2, borderBottom: '1px solid', borderColor: 'divider', '&:last-child': { border: 0, pb: 0 } }}>
      <Box sx={{ minWidth: 0 }}>
        <Typography variant="body2" sx={{ fontWeight: 500 }}>{label}</Typography>
        {sub && <Typography variant="caption" sx={{ display: 'block' }}>{sub}</Typography>}
      </Box>
      <Box sx={{ flexShrink: 0, textAlign: 'right' }}>{children}</Box>
    </Stack>
  )
}

function StatusChip({ ok, yes, no }: { ok: boolean; yes: string; no: string }) {
  const color = ok ? signal.ok : signal.error
  return <Chip label={ok ? yes : no} size="small" sx={{ bgcolor: alpha(color, 0.15), color }} />
}

const Value = ({ children }: { children: React.ReactNode }) => (
  <Typography variant="body2" sx={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', wordBreak: 'break-all' }}>{children}</Typography>
)

export default function Settings() {
  const [status, setStatus] = useState<SystemStatus | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  const fetchStatus = useCallback(
    () => systemApi.status()
      .then(s => { setStatus(s); setError('') })
      .catch(e => setError(errorMessage(e, 'Could not reach the API.')))
      .finally(() => setLoading(false)),
    [],
  )

  useEffect(() => { fetchStatus() }, [fetchStatus])          // `loading` starts true, so no state is set synchronously here
  const refresh = () => { setLoading(true); fetchStatus() }

  const c = status?.config
  const ollama = status?.ollama

  return (
    <Box sx={{ p: 3, maxWidth: 760 }}>
      <Stack direction="row" sx={{ alignItems: 'flex-start', justifyContent: 'space-between', mb: 3, gap: 2 }}>
        <Box>
          <Typography variant="h4" sx={{ fontWeight: 800 }}>Settings</Typography>
          <Typography sx={{ color: 'text.secondary' }}>What the server is running with, and whether its services are up</Typography>
        </Box>
        <Button variant="outlined" size="small" startIcon={loading ? <CircularProgress size={14} /> : <RefreshIcon />} onClick={refresh} disabled={loading}>
          Refresh
        </Button>
      </Stack>

      <Alert severity="info" sx={{ mb: 2.5 }}>
        These values come from the server's <code>.env</code> file and are read-only here. Edit <code>.env</code>, then run{' '}
        <code>docker compose restart api celery-worker</code>. API keys are never shown, only whether one is set.
      </Alert>
      {error && <Alert severity="error" sx={{ mb: 2.5 }}>{error}</Alert>}

      <SettingSection title="PDF Parser" icon={<TuneIcon fontSize="small" />}>
        {!c ? <Typography variant="body2" sx={{ color: 'text.secondary' }}>{loading ? 'Loading…' : 'Unavailable.'}</Typography> : <>
          <Row label="Default parser" sub="PARSER_PLUGIN. Used when an upload does not choose one"><Value>{c.parser_plugin}</Value></Row>
          <Row label="Default structurer" sub="STRUCTURER. How extracted text becomes options"><Value>{c.structurer}</Value></Row>
          <Row label="Parsed-document cache" sub="DOC_CACHE_TTL. Seconds a parsed document stays in Redis"><Value>{c.doc_cache_ttl}</Value></Row>
        </>}
      </SettingSection>

      <SettingSection title="AI / LLM Provider" icon={<SmartToyIcon fontSize="small" />}>
        {!c ? <Typography variant="body2" sx={{ color: 'text.secondary' }}>{loading ? 'Loading…' : 'Unavailable.'}</Typography> : <>
          <Row label="Default provider" sub="LLM_PLUGIN. Uploads and the AI page can override it"><Value>{c.llm_plugin}</Value></Row>
          <Row label="Gemini" sub={`${c.gemini_model} (embeddings: ${c.gemini_embed_model})`}>
            <StatusChip ok={c.gemini_key_set} yes="API key set" no="No API key" />
          </Row>
          <Row label="Claude" sub="ANTHROPIC_API_KEY"><StatusChip ok={c.anthropic_key_set} yes="API key set" no="No API key" /></Row>
          <Row label="Ollama" sub={c.ollama_base_url}>
            {ollama ? <StatusChip ok={ollama.ok} yes="Ready" no={ollama.detail.startsWith('unreachable') ? 'Unreachable' : 'Models missing'} />
              : <Chip label="Not the default" size="small" variant="outlined" />}
          </Row>
          {ollama && (['chat', 'embed', 'vision'] as const).map(k => (
            <Row key={k} label={`Ollama ${k} model`}
              sub={ollama.models[k].installed ? undefined : `Run: ollama pull ${ollama.models[k].name}`}>
              <Stack direction="row" sx={{ gap: 1, alignItems: 'center', justifyContent: 'flex-end' }}>
                <Value>{ollama.models[k].name}</Value>
                <StatusChip ok={ollama.models[k].installed} yes="Pulled" no="Not pulled" />
              </Stack>
            </Row>
          ))}
          {ollama && !ollama.models.embed.installed && (
            <Alert severity="warning" sx={{ mt: 1.5 }}>
              Without the embedding model the AI assistant falls back to keyword search. It still works, with less relevant results.
            </Alert>
          )}
        </>}
      </SettingSection>

      <SettingSection title="Infrastructure" icon={<StorageIcon fontSize="small" />}>
        {!status ? <Typography variant="body2" sx={{ color: 'text.secondary' }}>{loading ? 'Checking…' : 'Unavailable.'}</Typography> : <>
          <Row label="SQLite" sub="Primary application database"><StatusChip ok={status.services.database.ok} yes="Connected" no="Error" /></Row>
          <Row label="Redis" sub="Task queue and document cache">
            <StatusChip ok={status.services.redis.ok} yes="Connected" no="Unreachable" />
          </Row>
          <Row label="ChromaDB" sub="Vector store for RAG embeddings">
            <StatusChip ok={status.services.chroma.ok} yes="Connected" no="Unreachable" />
          </Row>
        </>}
      </SettingSection>
    </Box>
  )
}
