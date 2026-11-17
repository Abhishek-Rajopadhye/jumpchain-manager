import { Alert, Collapse, List, ListItem, ListItemText, Typography } from '@mui/material'
import WarningAmberIcon from '@mui/icons-material/WarningAmber'
import { Violation } from '../../api/jumpApi'

interface Props {
  violations: Violation[]
}

export default function ViolationsPanel({ violations }: Props) {
  if (violations.length === 0) return null

  return (
    <Collapse in>
      <Alert
        severity="warning"
        icon={<WarningAmberIcon />}
        sx={{ mb: 2, alignItems: 'flex-start' }}
      >
        <Typography variant="subtitle2" gutterBottom sx={{
          fontWeight: 700
        }}>
          {violations.length} rule violation{violations.length !== 1 ? 's' : ''} detected
        </Typography>
        <List dense disablePadding>
          {violations.map((v, i) => (
            <ListItem key={i} disableGutters sx={{ py: 0 }}>
              <ListItemText
                primary={`${v.option_title}: ${v.detail}`}
                slotProps={{
                  primary: { variant: 'body2' }
                }}
              />
            </ListItem>
          ))}
        </List>
      </Alert>
    </Collapse>
  );
}
