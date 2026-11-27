import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import {
  Box, Button, Card, CardContent, Chip, CircularProgress,
  Grid, Stack, Typography, alpha,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import LibraryBooksIcon from '@mui/icons-material/LibraryBooks'
import PeopleIcon from '@mui/icons-material/People'
import FlashOnIcon from '@mui/icons-material/FlashOn'
import CheckCircleIcon from '@mui/icons-material/CheckCircle'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import PendingIcon from '@mui/icons-material/Pending'
import { CharacterRow, DocumentRow, JumpHistoryEntry, characterApi, documentApi } from '../api/jumpApi'
import { brand, docStatusColor, signal, surface } from '../tokens'
import { pressable } from '../a11y'

function StatCard({ label, value, icon, color, sub }: {
  label: string; value: string | number; icon: React.ReactNode; color: string; sub?: string
}) {
  return (
    <Card sx={{ height: '100%', position: 'relative', overflow: 'hidden' }}>
      <Box sx={{ position: 'absolute', top: -20, right: -20, width: 90, height: 90, borderRadius: '50%', bgcolor: alpha(color, 0.10) }} />
      <CardContent sx={{ p: 2.5 }}>
        <Stack
          direction="row"
          sx={{
            alignItems: "center",
            justifyContent: "space-between",
            mb: 1.5
          }}>
          <Box sx={{ color, display: 'flex' }}>{icon}</Box>
          {sub && <Chip label={sub} size="small" sx={{ fontSize: 11, height: 18, bgcolor: alpha(color, 0.15), color }} />}
        </Stack>
        <Typography
          variant="h4"
          sx={{
            fontWeight: 800,
            lineHeight: 1
          }}>{value}</Typography>
        <Typography
          variant="caption"
          sx={{
            color: "text.secondary",
            mt: 0.5,
            display: "block"
          }}>{label}</Typography>
      </CardContent>
    </Card>
  );
}

function ChainTimeline({ jumps }: { jumps: { label: string; status: string }[] }) {
  return (
    <Box sx={{ overflowX: 'auto', py: 1 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', minWidth: jumps.length * 130 }}>
        {jumps.map((j, i) => (
          <Box key={i} sx={{ display: 'flex', alignItems: 'center' }}>
            {i > 0 && (
              <Box sx={{
                width: 44, height: 2, flexShrink: 0,
                background: j.status === 'completed'
                  ? `linear-gradient(90deg, ${brand.primary}, ${brand.secondary})`
                  : surface.track,
              }} />
            )}
            <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 1 }}>
              <Box sx={{
                width: 42, height: 42, borderRadius: '50%', border: '2px solid',
                borderColor: j.status === 'completed' ? 'primary.main' : j.status === 'in_progress' ? 'secondary.main' : 'divider',
                bgcolor: j.status === 'completed' ? alpha(brand.primary, 0.2) : j.status === 'in_progress' ? alpha(brand.secondary, 0.15) : 'transparent',
                display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0,
                boxShadow: j.status === 'completed' ? '0 0 16px rgba(124,77,255,0.45)' : j.status === 'in_progress' ? '0 0 16px rgba(0,188,212,0.35)' : 'none',
              }}>
                {j.status === 'completed' ? <CheckCircleIcon sx={{ fontSize: 18, color: 'primary.main' }} />
                  : j.status === 'in_progress' ? <PendingIcon sx={{ fontSize: 18, color: 'secondary.main' }} />
                  : <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: 'rgba(255,255,255,0.2)' }} />}
              </Box>
              <Typography
                variant="caption"
                sx={{
                  color: "text.secondary",
                  maxWidth: 78,
                  textAlign: 'center',
                  lineHeight: 1.3,
                  wordBreak: 'break-word'
                }}>
                {j.label}
              </Typography>
            </Box>
          </Box>
        ))}
      </Box>
    </Box>
  );
}

function DocRow({ doc, onClick }: { doc: DocumentRow; onClick: () => void }) {
  const c = docStatusColor[doc.status] ?? signal.idle
  return (
    <Box {...pressable(onClick)} sx={{ display: 'flex', alignItems: 'center', gap: 2, p: 1.5, borderRadius: 2, cursor: 'pointer', '&:hover': { bgcolor: surface.faint } }}>
      <Box sx={{ width: 34, height: 34, borderRadius: '8px', bgcolor: alpha(brand.primary, 0.15), display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
        <LibraryBooksIcon sx={{ fontSize: 16, color: 'primary.light' }} />
      </Box>
      <Box
        sx={{
          flex: 1,
          minWidth: 0
        }}>
        <Typography variant="body2" noWrap sx={{
          fontWeight: 600
        }}>{doc.name}</Typography>
        <Typography variant="caption" sx={{
          color: "text.secondary"
        }}>{doc.doc_type}</Typography>
      </Box>
      <Chip label={doc.status} size="small" sx={{ fontSize: 11, height: 18, bgcolor: alpha(c, 0.15), color: c }} />
    </Box>
  );
}

export default function Dashboard() {
  const navigate = useNavigate()
  const [docs, setDocs]     = useState<DocumentRow[]>([])
  const [chars, setChars]   = useState<CharacterRow[]>([])
  const [chain, setChain] = useState<JumpHistoryEntry[]>([])
  const [chainOwner, setChainOwner] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    Promise.all([documentApi.list(), characterApi.list()])
      .then(async ([d, c]) => {
        if (cancelled) return
        setDocs(d); setChars(c)
        // The chain shown is the most recently created character's real jump history.
        const featured = [...c].sort((a, b) => (b.created_at > a.created_at ? 1 : -1))[0]
        if (featured) {
          try {
            const ov = await characterApi.getOverview(featured.id)
            if (!cancelled) { setChain(ov.jumps ?? []); setChainOwner(ov.character.name) }
          } catch { /* the rest of the dashboard still works */ }
        }
      })
      .catch(() => {})
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  const parsedDocs  = docs.filter(d => d.status === 'parsed').length
  const pendingDocs = docs.filter(d => ['pending', 'parsing'].includes(d.status)).length
  const recentDocs  = [...docs].sort((a, b) => (b.created_at > a.created_at ? 1 : -1)).slice(0, 5)

  const totalJumps  = chars.reduce((n, c) => n + (c.summary?.completed_jumps ?? 0), 0)
  const timeline    = chain.map(j => ({ label: j.document_name, status: j.status }))
  const doneInChain = chain.filter(j => j.status === 'completed').length

  if (loading) return (
    <Box
      sx={{
        display: "flex",
        justifyContent: "center",
        alignItems: "center",
        minHeight: "50vh"
      }}><CircularProgress size={32} /></Box>
  );

  return (
    <Box sx={{ p: 3, maxWidth: 1200 }}>
      <Box sx={{
        mb: 3
      }}>
        <Typography variant="h4" gutterBottom sx={{
          fontWeight: 800
        }}>Welcome back, Jumper</Typography>
        <Typography sx={{
          color: "text.secondary"
        }}>
          {docs.length === 0 ? 'Upload your first CYOA document to get started.'
            : `${parsedDocs} document${parsedDocs !== 1 ? 's' : ''} ready · ${chars.length} character${chars.length !== 1 ? 's' : ''} active`}
        </Typography>
      </Box>

      <Grid container spacing={2} sx={{
        mb: 3
      }}>
        {[
          { label: 'Documents',  value: docs.length,  icon: <LibraryBooksIcon />, color: brand.primary, sub: pendingDocs > 0 ? `${pendingDocs} processing` : undefined },
          { label: 'Parsed',     value: parsedDocs,   icon: <CheckCircleIcon />,  color: signal.ok },
          { label: 'Characters', value: chars.length, icon: <PeopleIcon />,       color: brand.secondary },
          { label: 'Jumps',      value: totalJumps,            icon: <FlashOnIcon />,      color: signal.warn },
        ].map(s => (
          <Grid key={s.label} size={{ xs: 6, sm: 3 }}>
            <StatCard {...s} />
          </Grid>
        ))}
      </Grid>

      <Grid container spacing={2.5}>
        <Grid size={12}>
          <Card>
            <CardContent sx={{ p: 2.5 }}>
              <Stack
                direction="row"
                sx={{
                  alignItems: "center",
                  justifyContent: "space-between",
                  mb: 2
                }}>
                <Box>
                  <Typography variant="subtitle1">Active Chain</Typography>
                  <Typography variant="caption" sx={{
                    color: "text.secondary"
                  }}>
                    {chars.length === 0 ? 'Create a character to begin your chain'
                      : chain.length === 0 ? `${chainOwner} has not started a jump yet`
                      : `${chainOwner}: ${doneInChain} of ${chain.length} jump${chain.length !== 1 ? 's' : ''} completed`}
                  </Typography>
                </Box>
                <Button size="small" variant="outlined" onClick={() => navigate('/characters')}>Manage</Button>
              </Stack>
              {chars.length === 0
                ? <Box sx={{ textAlign: 'center', py: 3 }}>
                    <Typography
                      variant="body2"
                      sx={{
                        color: "text.secondary",
                        mb: 2
                      }}>No active chain yet.</Typography>
                    <Button variant="contained" startIcon={<AddIcon />} onClick={() => navigate('/characters')}>Create Character</Button>
                  </Box>
                : chain.length === 0
                  ? <Box sx={{ textAlign: 'center', py: 3 }}>
                      <Typography variant="body2" sx={{ color: "text.secondary", mb: 2 }}>No jumps yet.</Typography>
                      <Button variant="contained" onClick={() => navigate('/characters')}>Start a jump</Button>
                    </Box>
                  : <ChainTimeline jumps={timeline} />}
            </CardContent>
          </Card>
        </Grid>

        <Grid size={{ xs: 12, md: 6 }}>
          <Card sx={{ height: '100%' }}>
            <CardContent sx={{ p: 2.5 }}>
              <Stack
                direction="row"
                sx={{
                  alignItems: "center",
                  justifyContent: "space-between",
                  mb: 1.5
                }}>
                <Typography variant="subtitle1">Recent Documents</Typography>
                <Button size="small" onClick={() => navigate('/library')}>View all</Button>
              </Stack>
              {recentDocs.length === 0
                ? <Box sx={{ textAlign: 'center', py: 3 }}>
                    <Typography
                      variant="body2"
                      sx={{
                        color: "text.secondary",
                        mb: 2
                      }}>No documents yet.</Typography>
                    <Button variant="contained" startIcon={<AddIcon />} onClick={() => navigate('/library')}>Upload PDF</Button>
                  </Box>
                : recentDocs.map(d => <DocRow key={d.id} doc={d} onClick={() => navigate('/library')} />)}
            </CardContent>
          </Card>
        </Grid>

        <Grid size={{ xs: 12, md: 6 }}>
          <Card sx={{ height: '100%' }}>
            <CardContent sx={{ p: 2.5 }}>
              <Typography variant="subtitle1" sx={{
                mb: 1.5
              }}>Quick Actions</Typography>
              <Stack spacing={1}>
                {[
                  { label: 'Upload a document',    sub: 'Add a CYOA PDF',              icon: <LibraryBooksIcon />,  path: '/library',    color: brand.primary },
                  { label: 'Create a character',   sub: 'Start a new jumper identity', icon: <PeopleIcon />,        path: '/characters', color: brand.secondary },
                  { label: 'AI build assistant',   sub: 'Get a suggested build',       icon: <AutoAwesomeIcon />,   path: '/ai',         color: signal.warn },
                ].map(a => (
                  <Box key={a.path} {...pressable(() => navigate(a.path))} sx={{
                    display: 'flex', alignItems: 'center', gap: 2, p: 1.5, borderRadius: 2,
                    cursor: 'pointer', border: '1px solid transparent', transition: 'all 0.15s',
                    '&:hover': { bgcolor: alpha(a.color, 0.08), borderColor: alpha(a.color, 0.2) },
                  }}>
                    <Box sx={{ width: 36, height: 36, borderRadius: '8px', bgcolor: alpha(a.color, 0.15), display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                      <Box sx={{ color: a.color, display: 'flex' }}>{a.icon}</Box>
                    </Box>
                    <Box sx={{
                      flex: 1
                    }}>
                      <Typography variant="body2" sx={{
                        fontWeight: 600
                      }}>{a.label}</Typography>
                      <Typography variant="caption" sx={{
                        color: "text.secondary"
                      }}>{a.sub}</Typography>
                    </Box>
                  </Box>
                ))}
              </Stack>
            </CardContent>
          </Card>
        </Grid>
      </Grid>
    </Box>
  );
}
