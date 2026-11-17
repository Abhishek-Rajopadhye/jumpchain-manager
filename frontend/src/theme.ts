import { createTheme } from '@mui/material/styles'

export const theme = createTheme({
  palette: {
    mode: 'dark',
    primary:   { main: '#7c4dff', light: '#b47cff', dark: '#4d2fb3' },
    secondary: { main: '#00bcd4', light: '#5ef0ff', dark: '#008ba3' },
    success:   { main: '#4caf50' },
    warning:   { main: '#ff9800' },
    error:     { main: '#f44336' },
    background: { default: '#080b10', paper: '#0f1318' },
    divider: 'rgba(255,255,255,0.07)',
    text: { primary: '#e8eaf0', secondary: '#8892a4' },
  },
  typography: {
    fontFamily: '"Inter", "DM Sans", system-ui, sans-serif',
    h1: { fontWeight: 800, letterSpacing: '-0.03em' },
    h2: { fontWeight: 700, letterSpacing: '-0.02em' },
    h3: { fontWeight: 700, letterSpacing: '-0.02em' },
    h4: { fontWeight: 700, letterSpacing: '-0.015em' },
    h5: { fontWeight: 600 },
    h6: { fontWeight: 600 },
    subtitle1: { fontWeight: 600 },
    subtitle2: { fontWeight: 600, color: '#8892a4' },
    body2: { color: '#c5cad6' },
    caption: { color: '#8892a4', fontSize: '0.72rem' },
  },
  shape: { borderRadius: 10 },
  components: {
    MuiCard: {
      styleOverrides: {
        root: {
          background: '#0f1318',
          border: '1px solid rgba(255,255,255,0.07)',
          backgroundImage: 'none',
        },
      },
    },
    MuiPaper: {
      styleOverrides: { root: { backgroundImage: 'none' } },
    },
    MuiButton: {
      styleOverrides: {
        root: { textTransform: 'none', fontWeight: 600, borderRadius: 8 },
        contained: {
          background: 'linear-gradient(135deg, #7c4dff 0%, #5c35cc 100%)',
          boxShadow: '0 0 20px rgba(124,77,255,0.3)',
          '&:hover': { boxShadow: '0 0 28px rgba(124,77,255,0.5)' },
        },
      },
    },
    MuiChip: {
      styleOverrides: { root: { fontWeight: 600, fontSize: '0.72rem' } },
    },
    MuiLinearProgress: {
      styleOverrides: { root: { borderRadius: 4 } },
    },
    MuiAccordion: {
      styleOverrides: { root: { backgroundImage: 'none' } },
    },
  },
})
