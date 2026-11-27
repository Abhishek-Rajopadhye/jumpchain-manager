import { Box, Button, Card, CardContent, Chip, IconButton, LinearProgress, Stack, Tooltip, Typography, alpha } from '@mui/material'
import RefreshIcon from '@mui/icons-material/Refresh'
import DeleteIcon from '@mui/icons-material/Delete'
import VisibilityIcon from '@mui/icons-material/Visibility'
import LibraryBooksIcon from '@mui/icons-material/LibraryBooks'
import CheckCircleIcon from '@mui/icons-material/CheckCircle'
import ErrorIcon from '@mui/icons-material/Error'
import PendingIcon from '@mui/icons-material/Pending'
import { DocumentRow } from '../../api/jumpApi'
import { brand, signal } from '../../tokens'
import { pressable } from '../../a11y'

const STATUS_META: Record<string, { color: string; icon: React.ReactNode; label: string }> = {
  parsed:  { color: signal.ok, icon: <CheckCircleIcon sx={{ fontSize: 14 }} />, label: 'Parsed' },
  parsing: { color: signal.warn, icon: <PendingIcon sx={{ fontSize: 14 }} />,     label: 'Parsing…' },
  pending: { color: signal.idle, icon: <PendingIcon sx={{ fontSize: 14 }} />,     label: 'Pending' },
  failed:  { color: signal.error, icon: <ErrorIcon sx={{ fontSize: 14 }} />,       label: 'Failed' },
}

export default function DocCard({ doc, onDelete, onReparse, onVision, onClick }: {
  doc: DocumentRow; onDelete: () => void; onReparse: () => void; onVision: () => void; onClick: () => void
}) {
  const meta = STATUS_META[doc.status] ?? STATUS_META.pending
  const imageOnly = doc.status === 'failed' && /only images/i.test(doc.error_msg ?? '')
  return (
    <Card
      {...pressable(onClick, { nested: true })}
      sx={{ cursor: 'pointer', transition: 'all 0.15s', '&:hover': { borderColor: 'primary.dark', boxShadow: '0 0 0 1px rgba(124,77,255,0.3)' } }}
    >
      <CardContent sx={{ p: 2 }}>
        <Stack direction="row" spacing={1.5} sx={{
          alignItems: "flex-start"
        }}>
          <Box sx={{
            width: 42, height: 42, borderRadius: '10px', flexShrink: 0,
            bgcolor: alpha(brand.primary, 0.14),
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}>
            <LibraryBooksIcon sx={{ color: 'primary.light', fontSize: 20 }} />
          </Box>
          <Box
            sx={{
              flex: 1,
              minWidth: 0
            }}>
            <Typography variant="body2" noWrap title={doc.name} sx={{
              fontWeight: 700
            }}>{doc.name}</Typography>
            <Stack
              direction="row"
              sx={{
                alignItems: "center",
                gap: 0.8,
                mt: 0.4,
                flexWrap: "wrap"
              }}>
              <Chip
                label={doc.doc_type}
                size="small"
                sx={{ fontSize: 11, height: 18, bgcolor: alpha(brand.secondary, 0.12), color: brand.secondary }}
              />
              <Chip
                icon={meta.icon as React.ReactElement}
                label={meta.label}
                size="small"
                sx={{ fontSize: 11, height: 18, bgcolor: alpha(meta.color, 0.12), color: meta.color,
                  '& .MuiChip-icon': { color: meta.color, ml: '4px' } }}
              />
            </Stack>
            {doc.status === 'parsing' && <LinearProgress sx={{ mt: 1, height: 3 }} color="warning" />}
            {doc.parsed_at && (
              <Typography
                variant="caption"
                sx={{
                  color: "text.secondary",
                  mt: 0.5,
                  display: "block"
                }}>
                Parsed {new Date(doc.parsed_at).toLocaleDateString()}
              </Typography>
            )}
            {doc.error_msg && (
              <Typography
                variant="caption"
                noWrap
                title={doc.error_msg}
                sx={{
                  color: "error.main",
                  mt: 0.5,
                  display: "block"
                }}>
                {doc.error_msg}
              </Typography>
            )}
          </Box>
        </Stack>

        <Stack
          direction="row"
          sx={{
            justifyContent: "flex-end",
            gap: 0.5,
            mt: 1.5
          }}>
          {imageOnly && (
            <Button size="small" variant="outlined" startIcon={<VisibilityIcon sx={{ fontSize: 14 }} />}
              onClick={e => { e.stopPropagation(); onVision() }} sx={{ fontSize: 11, py: 0.25 }}>
              Parse with AI vision
            </Button>
          )}
          <Tooltip title="Re-parse">
            <IconButton size="small" onClick={e => { e.stopPropagation(); onReparse() }}>
              <RefreshIcon sx={{ fontSize: 15 }} />
            </IconButton>
          </Tooltip>
          <Tooltip title="Delete">
            <IconButton size="small" color="error" onClick={e => { e.stopPropagation(); onDelete() }}>
              <DeleteIcon sx={{ fontSize: 15 }} />
            </IconButton>
          </Tooltip>
        </Stack>
      </CardContent>
    </Card>
  );
}
