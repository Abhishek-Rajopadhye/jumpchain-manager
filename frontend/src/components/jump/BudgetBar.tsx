import { Box, Chip, LinearProgress, Stack, Tooltip, Typography } from '@mui/material'
import AccountBalanceWalletIcon from '@mui/icons-material/AccountBalanceWallet'
import { CurrencyBudget, Stipend } from '../../api/jumpApi'

interface Props {
  currencies: Record<string, CurrencyBudget>
  stipends?: Stipend[]
}

export default function BudgetBar({ currencies, stipends = [] }: Props) {
  const entries = Object.values(currencies)

  return (
    <Box
      sx={{
        position: 'sticky',
        top: 64,
        zIndex: 100,
        bgcolor: 'background.paper',
        borderBottom: '1px solid',
        borderColor: 'divider',
        px: 3,
        py: 1.5,
        display: 'flex',
        alignItems: 'center',
        gap: 3,
        flexWrap: 'wrap',
      }}
    >
      <AccountBalanceWalletIcon sx={{ color: 'primary.main', fontSize: 20 }} />

      {entries.map(cur => {
        const pct = Math.max(0, Math.min(100, (cur.available / cur.starting_budget) * 100))
        const color = pct > 50 ? 'primary' : pct > 20 ? 'warning' : 'error'

        return (
          <Tooltip
            key={cur.name}
            title={`${cur.available.toFixed(0)} / ${cur.starting_budget} ${cur.name} remaining`}
          >
            <Box sx={{ minWidth: 140 }}>
              <Stack direction="row" sx={{ justifyContent: 'space-between', mb: 0.3 }}>
                <Typography variant="caption" sx={{ fontWeight: 600, color: 'text.secondary' }}>
                  {cur.name}
                  {cur.type === 'persistent' && (
                    <Chip label="P" size="small" sx={{ ml: 0.5, height: 18, fontSize: 11 }} />
                  )}
                </Typography>
                <Typography variant="caption" sx={{ fontWeight: 700, color: `${color}.main` }}>
                  {cur.available.toFixed(0)}
                </Typography>
              </Stack>
              <LinearProgress variant="determinate" value={pct} color={color} sx={{ height: 5, borderRadius: 2 }} />
            </Box>
          </Tooltip>
        )
      })}

      {stipends.map(st => {
        const pct = st.amount > 0 ? Math.max(0, Math.min(100, (st.remaining / st.amount) * 100)) : 0
        return (
          <Tooltip
            key={st.section_id}
            title={
              `${st.remaining} of ${st.amount} ${st.currency} left. It can only be spent on ${st.section_title}, and is used before the main budget.` +
              (st.overflow > 0 ? ` ${st.overflow} ${st.currency} of purchases here has come from the main budget.` : '')
            }
          >
            <Box sx={{ minWidth: 150 }} aria-label={`${st.section_title} stipend`}>
              <Stack direction="row" sx={{ justifyContent: 'space-between', mb: 0.3 }}>
                <Typography variant="caption" sx={{ fontWeight: 600, color: 'text.secondary' }}>{st.section_title} stipend</Typography>
                <Typography variant="caption" sx={{ fontWeight: 700, color: pct > 0 ? 'success.main' : 'text.disabled' }}>
                  {st.remaining.toFixed(0)}
                </Typography>
              </Stack>
              <LinearProgress variant="determinate" value={pct} color="success" sx={{ height: 5, borderRadius: 2 }} />
            </Box>
          </Tooltip>
        )
      })}
    </Box>
  )
}
