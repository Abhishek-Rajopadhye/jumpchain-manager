import { useState } from 'react'
import { Box, Button, Card, Chip, CircularProgress, Stack, Tooltip, Typography } from '@mui/material'
import CheckCircleIcon from '@mui/icons-material/CheckCircle'
import LockIcon from '@mui/icons-material/Lock'
import InfoOutlinedIcon from '@mui/icons-material/InfoOutlined'
import { OptionState } from '../../api/jumpApi'
import CostBreakdown, { hasBreakdown } from './CostBreakdown'

interface Props {
  option: OptionState
  onToggle: (optionId: string) => void
  toggling: boolean
  /** Show every description in full (otherwise long ones are clamped with "Show more"). */
  expandAll?: boolean
}

const LONG_DESCRIPTION = 260

export default function OptionCard({ option, onToggle, toggling, expandAll = false }: Props) {
  const {
    option_id, title, cost, effective_cost, currency, is_free, is_drawback, selected, affordable,
    req_met, incompat_clear, description = '', tags = [], lock_reason = '', cost_info,
  } = option
  const [open, setOpen] = useState(false)

  const locked = !req_met || !incompat_clear
  const disabled = (locked && !selected) || (!affordable && !selected && !is_drawback)
  const best = cost_info?.discounts.find(d => d.applied)
  const shown = selected && cost_info?.paid != null ? cost_info.paid : effective_cost
  const discounted = !is_free && !is_drawback && shown < cost
  const long = description.length > LONG_DESCRIPTION
  const clamped = long && !open && !expandAll
  const explain = hasBreakdown(option)

  const price = is_free ? 'Free' : is_drawback ? `+${cost} ${currency}` : `${shown} ${currency}`
  const priceColor = is_drawback ? 'success.main' : selected ? 'primary.main' : 'text.primary'

  const activate = () => {
    if (toggling || (disabled && !selected)) return
    onToggle(option_id)
  }

  return (
    <Card
      variant="outlined"
      role="checkbox"
      aria-checked={selected}
      aria-disabled={disabled && !selected}
      tabIndex={0}
      onClick={activate}
      onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); activate() } }}
      sx={{
        cursor: disabled && !selected ? 'not-allowed' : 'pointer',
        borderColor: selected ? 'primary.main' : 'divider',
        bgcolor: selected ? 'rgba(124,77,255,0.10)' : is_drawback ? 'rgba(244,67,54,0.04)' : 'background.paper',
        opacity: disabled && !selected ? 0.6 : 1,
        transition: 'border-color 0.15s ease, box-shadow 0.15s ease',
        '&:hover': disabled && !selected ? {} : { borderColor: 'primary.light', boxShadow: 2 },
        '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.light' },
      }}
    >
      <Stack direction="row" spacing={1.5} sx={{ p: '12px 14px', alignItems: 'flex-start' }}>
        <Box sx={{ pt: 0.25, minWidth: 20 }}>
          {toggling ? <CircularProgress size={16} />
            : selected ? <CheckCircleIcon sx={{ fontSize: 18, color: 'primary.main' }} />
            : locked ? <LockIcon sx={{ fontSize: 16, color: 'text.disabled' }} /> : null}
        </Box>

        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'flex-start', gap: 2 }}>
            <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', minWidth: 0 }}>
              <Typography variant="body2" sx={{ fontWeight: selected ? 700 : 600 }}>{title}</Typography>
              {tags.map(t => <Chip key={t} label={t} size="small" variant="outlined" sx={{ height: 18, fontSize: 10 }} />)}
            </Stack>

            <Tooltip
              title={explain ? <CostBreakdown option={option} /> : ''}
              disableHoverListener={!explain}
              placement="left"
              arrow
              enterDelay={100}
              slotProps={{ tooltip: { sx: { maxWidth: 380 } } }}
            >
              <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', flexShrink: 0 }}>
                {best && (
                  <Chip
                    label={`${best.label} · ${best.via.slice(0, 2).join(', ')}${best.via.length > 2 ? '…' : ''}`}
                    size="small" color="secondary" sx={{ height: 20, fontSize: 10 }}
                  />
                )}
                {discounted && (
                  <Typography variant="caption" sx={{ textDecoration: 'line-through', color: 'text.disabled' }}>{cost}</Typography>
                )}
                <Typography variant="body2" sx={{ fontWeight: 700, color: priceColor }}>{price}</Typography>
                {explain && <InfoOutlinedIcon sx={{ fontSize: 14, color: 'text.disabled' }} />}
              </Stack>
            </Tooltip>
          </Stack>

          {description && (
            <>
              <Typography
                variant="body2"
                sx={{
                  color: 'text.secondary', mt: 0.5, whiteSpace: 'pre-line',
                  ...(clamped && { display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical', overflow: 'hidden' }),
                }}
              >
                {description}
              </Typography>
              {long && !expandAll && (
                <Button
                  size="small" variant="text"
                  onClick={e => { e.stopPropagation(); setOpen(o => !o) }}
                  sx={{ p: 0, minWidth: 0, mt: 0.25, fontSize: 12 }}
                >
                  {open ? 'Show less' : 'Show more'}
                </Button>
              )}
            </>
          )}

          {lock_reason && !selected && (
            <Typography variant="caption" sx={{ display: 'block', mt: 0.5, color: 'warning.main' }}>{lock_reason}</Typography>
          )}
        </Box>
      </Stack>
    </Card>
  )
}
