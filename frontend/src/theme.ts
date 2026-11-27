import { createTheme } from '@mui/material/styles'
import { brand, signal, surface } from './tokens'

export const theme = createTheme({
  palette: {
    mode: 'dark',
    primary:   { main: brand.primary, light: brand.primaryLight, dark: brand.primaryDark },
    secondary: { main: brand.secondary, light: '#5ef0ff', dark: '#008ba3' },
    success:   { main: signal.ok },
    warning:   { main: signal.warn },
    error:     { main: signal.error },
    background: { default: surface.page, paper: surface.card },
    divider: surface.hairline,
    text: { primary: '#e8eaf0', secondary: signal.idle },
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
    subtitle2: { fontWeight: 600, color: signal.idle },
    body2: { color: '#c5cad6' },
    caption: { color: signal.idle, fontSize: '0.75rem' },
  },
  shape: { borderRadius: 10 },
  components: {
    // Keyboard focus must always be visible (several clickable cards are not native buttons), and
    // motion is switched off for people who ask for that in their OS settings.
    MuiCssBaseline: {
      styleOverrides: `
        :focus-visible { outline: 2px solid ${brand.primaryLight}; outline-offset: 2px; }
        @media (prefers-reduced-motion: reduce) {
          *, *::before, *::after { animation-duration: 0.01ms !important; animation-iteration-count: 1 !important; transition-duration: 0.01ms !important; scroll-behavior: auto !important; }
        }
      `,
    },
    MuiCard: {
      styleOverrides: {
        root: {
          background: surface.card,
          border: `1px solid ${surface.hairline}`,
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
          background: `linear-gradient(135deg, ${brand.primary} 0%, #5c35cc 100%)`,
          boxShadow: '0 0 20px rgba(124,77,255,0.3)',
          '&:hover': { boxShadow: '0 0 28px rgba(124,77,255,0.5)' },
        },
      },
    },
    MuiChip: {
      styleOverrides: { root: { fontWeight: 600, fontSize: '0.75rem' } },
    },
    MuiLinearProgress: {
      styleOverrides: { root: { borderRadius: 4 } },
    },
    MuiAccordion: {
      styleOverrides: { root: { backgroundImage: 'none' } },
    },
  },
})
