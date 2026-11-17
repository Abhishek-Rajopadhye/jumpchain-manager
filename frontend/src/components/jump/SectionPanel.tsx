import { Fragment, useState } from 'react'
import {
  Accordion, AccordionDetails, AccordionSummary,
  Box, Chip, Stack, Tooltip, Typography,
} from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { OptionState, SectionMeta, Stipend } from '../../api/jumpApi'
import OptionCard from './OptionCard'

const SECTION_TYPE_COLORS: Record<string, string> = {
  origins:    '#7c4dff',
  perks:      '#00bcd4',
  items:      '#4caf50',
  companions: '#ff9800',
  drawbacks:  '#f44336',
  warehouse:  '#607d8b',
  transport:  '#26a69a',
  scenarios:  '#ab47bc',
  general:    '#9e9e9e',
}

interface Props {
  section: SectionMeta
  optionStates: OptionState[]
  onToggle: (optionId: string) => void
  togglingId: string | null
  defaultExpanded?: boolean
  stipend?: Stipend
  expandAllDescriptions?: boolean
}

export default function SectionPanel({
  section, optionStates, onToggle, togglingId, defaultExpanded = true, stipend, expandAllDescriptions = false,
}: Props) {
  const [expanded, setExpanded] = useState(defaultExpanded)

  const options = section.option_ids
    .map(id => optionStates.find(o => o.option_id === id))
    .filter(Boolean) as OptionState[]

  const selectedCount = options.filter(o => o.selected).length
  const color = SECTION_TYPE_COLORS[section.type] ?? SECTION_TYPE_COLORS.general

  return (
    <Accordion
      expanded={expanded}
      onChange={(_, v) => setExpanded(v)}
      disableGutters
      elevation={0}
      sx={{
        border: '1px solid',
        borderColor: 'divider',
        borderRadius: '8px !important',
        '&:before': { display: 'none' },
        mb: 1.5,
      }}
    >
      <AccordionSummary
        expandIcon={<ExpandMoreIcon />}
        sx={{
          borderRadius: '8px',
          bgcolor: expanded ? 'rgba(255,255,255,0.03)' : 'transparent',
          minHeight: 52,
          '& .MuiAccordionSummary-content': { alignItems: 'center', gap: 1.5 },
        }}
      >
        <Box sx={{ width: 4, height: 28, borderRadius: 2, bgcolor: color, flexShrink: 0 }} />
        <Typography variant="subtitle1" sx={{ fontWeight: 700, flex: 1 }}>{section.title}</Typography>
        {stipend && (
          <Tooltip
            title={`${stipend.remaining} of ${stipend.amount} ${stipend.currency} left. Purchases here use this stipend first, then the main budget.`}
          >
            <Chip
              label={`Stipend: ${stipend.remaining}/${stipend.amount} ${stipend.currency} left`}
              size="small" color={stipend.remaining > 0 ? 'success' : 'default'} variant="outlined"
              sx={{ fontSize: 10 }}
            />
          </Tooltip>
        )}
        <Chip
          label={section.type}
          size="small"
          sx={{ bgcolor: color + '22', color, fontWeight: 600, fontSize: 10, mr: 1 }}
        />
        {selectedCount > 0 && (
          <Chip label={`${selectedCount} selected`} size="small" color="primary" variant="outlined" sx={{ fontSize: 10 }} />
        )}
      </AccordionSummary>

      <AccordionDetails sx={{ p: 2, pt: 1 }}>
        <Stack spacing={1}>
          {options.map((opt, i) => (
            <Fragment key={opt.option_id}>
              {opt.subsection && opt.subsection !== options[i - 1]?.subsection && (
                <Typography variant="overline" sx={{ color: 'text.secondary', display: 'block', mt: i ? 1.5 : 0 }}>
                  {opt.subsection}
                </Typography>
              )}
              <OptionCard
                option={opt}
                onToggle={onToggle}
                toggling={togglingId === opt.option_id}
                expandAll={expandAllDescriptions}
              />
            </Fragment>
          ))}
          {options.length === 0 && (
            <Typography variant="body2" sx={{ color: 'text.disabled', py: 1 }}>No options in this section.</Typography>
          )}
        </Stack>
      </AccordionDetails>
    </Accordion>
  )
}
