import { Box, Divider, Stack, Typography } from '@mui/material'
import { OptionState } from '../../api/jumpApi'
import { tint } from '../../tokens'

const fmt = (n: number) => (Math.round(n * 100) / 100).toString()

/** Does this option have anything worth explaining about its price? */
export function hasBreakdown(o: OptionState): boolean {
  const ci = o.cost_info
  if (!ci) return false
  return ci.discounts.length > 0 || ci.potential_discounts.length > 0 || !!ci.funding || !!o.cost_note || o.is_drawback
}

function Row({ label, value, strong, color }: { label: React.ReactNode; value?: React.ReactNode; strong?: boolean; color?: string }) {
  return (
    <Stack direction="row" sx={{ justifyContent: 'space-between', gap: 2 }}>
      <Typography variant="caption" sx={{ fontWeight: strong ? 700 : 400, color: color ?? 'inherit' }}>{label}</Typography>
      {value !== undefined && <Typography variant="caption" sx={{ fontWeight: strong ? 700 : 400, color: color ?? 'inherit', whiteSpace: 'nowrap' }}>{value}</Typography>}
    </Stack>
  )
}

/** Hover content for an option's price: what changes the cost and how it will be paid for. */
export default function CostBreakdown({ option }: { option: OptionState }) {
  const ci = option.cost_info
  const cur = option.currency
  if (!ci) return null
  const applied = ci.discounts.find(d => d.applied)
  const unused = ci.discounts.filter(d => !d.applied)
  const youPay = option.selected && ci.paid != null ? ci.paid : ci.effective_cost

  return (
    <Box sx={{ py: 0.5, minWidth: 230 }} aria-label="Cost breakdown">
      {option.is_drawback ? (
        <Row label="Taking this gives you" value={`+${fmt(ci.list_price)} ${cur}`} strong color={tint.gain} />
      ) : (
        <>
          <Row label="List price" value={`${fmt(ci.list_price)} ${cur}`} />
          {applied && (
            <Row
              label={`${applied.label}: ${applied.via.join(', ')} selected`}
              value={`−${fmt(applied.amount)} ${cur}`}
              color={tint.discount}
            />
          )}
          {unused.map((d, i) => (
            <Row key={i} label={`${d.label} (${d.via.join(', ')}): not used, a better discount applies`} color={tint.muted} />
          ))}
          {!option.is_free && <Divider sx={{ my: 0.5, borderColor: 'rgba(255,255,255,0.2)' }} />}
          <Row label={option.selected ? 'You paid' : 'You pay'} value={option.is_free ? 'Free' : `${fmt(youPay)} ${cur}`} strong />
        </>
      )}

      {ci.funding && (
        <Box sx={{ mt: 0.75 }}>
          <Row
            label={`From the ${ci.funding.pool} stipend`}
            value={`${fmt(ci.funding.stipend_covered)} ${cur}`}
            color={tint.stipend}
          />
          <Row label="From the main budget" value={`${fmt(ci.funding.main)} ${cur}`} />
          <Typography variant="caption" sx={{ opacity: 0.7, display: 'block' }}>
            {fmt(ci.funding.stipend_remaining)} {cur} of the stipend left before this
          </Typography>
        </Box>
      )}

      {ci.potential_discounts.length > 0 && (
        <Box sx={{ mt: 0.75 }}>
          <Typography variant="caption" sx={{ fontWeight: 700, display: 'block' }}>Other discounts, if you pick:</Typography>
          {ci.potential_discounts.map((p, i) => (
            <Typography key={i} variant="caption" sx={{ display: 'block', opacity: 0.85 }}>
              {p.requires_any.join(', ')}{p.more > 0 ? ` and ${p.more} more` : ''}: {p.label}
            </Typography>
          ))}
        </Box>
      )}

      {option.cost_note && (
        <Typography variant="caption" sx={{ display: 'block', mt: 0.75, fontStyle: 'italic', opacity: 0.85 }}>{option.cost_note}</Typography>
      )}
    </Box>
  )
}
