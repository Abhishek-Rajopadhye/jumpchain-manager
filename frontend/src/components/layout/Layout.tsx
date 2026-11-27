import React, { useState } from 'react'
import {
  Box, Drawer, List, ListItemButton, ListItemIcon, ListItemText,
  Typography, Toolbar, AppBar, IconButton, Tooltip, Divider, Avatar,
} from '@mui/material'
import DashboardIcon from '@mui/icons-material/Dashboard'
import LibraryBooksIcon from '@mui/icons-material/LibraryBooks'
import PeopleIcon from '@mui/icons-material/People'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import HubIcon from '@mui/icons-material/Hub'
import SettingsIcon from '@mui/icons-material/Settings'
import MenuIcon from '@mui/icons-material/Menu'
import FlashOnIcon from '@mui/icons-material/FlashOn'
import { useNavigate, useLocation } from 'react-router'
import { brand, surface } from '../../tokens'

const DRAWER_WIDTH = 224

const NAV = [
  { label: 'Dashboard',  icon: <DashboardIcon fontSize="small" />,     path: '/' },
  { label: 'Library',    icon: <LibraryBooksIcon fontSize="small" />,   path: '/library' },
  { label: 'Characters', icon: <PeopleIcon fontSize="small" />,          path: '/characters' },
  { label: 'Graph',      icon: <HubIcon fontSize="small" />,            path: '/graph' },
  { label: 'AI',         icon: <AutoAwesomeIcon fontSize="small" />,    path: '/ai' },
  { label: 'Settings',   icon: <SettingsIcon fontSize="small" />,       path: '/settings' },
]

export default function Layout({ children }: { children: React.ReactNode }) {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [collapsed, setCollapsed] = useState(false)
  const w = collapsed ? 64 : DRAWER_WIDTH

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh', bgcolor: 'background.default' }}>
      {/* ── Top bar ── */}
      <AppBar
        position="fixed"
        elevation={0}
        sx={{
          zIndex: t => t.zIndex.drawer + 1,
          bgcolor: surface.chrome,
          backdropFilter: 'blur(12px)',
          borderBottom: `1px solid ${surface.hairline}`,
        }}
      >
        <Toolbar sx={{ gap: 1.5 }}>
          <IconButton size="small" onClick={() => setCollapsed(c => !c)} sx={{ color: 'text.secondary' }}>
            <MenuIcon fontSize="small" />
          </IconButton>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flex: 1 }}>
            <Box sx={{
              width: 28, height: 28, borderRadius: '7px',
              background: `linear-gradient(135deg, ${brand.primary}, ${brand.secondary})`,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
            }}>
              <FlashOnIcon sx={{ fontSize: 16, color: '#fff' }} />
            </Box>
            <Typography
              variant="subtitle1"
              sx={{
                fontWeight: 800,
                letterSpacing: "-0.02em",
                color: "text.primary"
              }}>
              Jumpchain
            </Typography>
          </Box>
          <Avatar sx={{ width: 30, height: 30, bgcolor: 'primary.dark', fontSize: 13, fontWeight: 700 }}>
            J
          </Avatar>
        </Toolbar>
      </AppBar>

      {/* ── Sidebar ── */}
      <Drawer
        variant="permanent"
        sx={{
          width: w, flexShrink: 0,
          '& .MuiDrawer-paper': {
            width: w, boxSizing: 'border-box',
            bgcolor: surface.chrome,
            borderRight: `1px solid ${surface.hairline}`,
            transition: 'width 0.2s ease',
            overflowX: 'hidden',
          },
        }}
      >
        <Toolbar />
        <Box sx={{ px: 1, pt: 1.5, flex: 1 }}>
          <List dense disablePadding>
            {NAV.map(({ label, icon, path }) => {
              const active = pathname === path || (path !== '/' && pathname.startsWith(path))
              return (
                <ListItemButton
                  key={path}
                  selected={active}
                  onClick={() => navigate(path)}
                  sx={{
                    borderRadius: '8px', mb: 0.5, minHeight: 40,
                    px: collapsed ? 1.5 : 1.5,
                    justifyContent: collapsed ? 'center' : 'flex-start',
                    '&.Mui-selected': {
                      bgcolor: 'rgba(124,77,255,0.15)',
                      '& .MuiListItemIcon-root': { color: 'primary.light' },
                      '& .MuiListItemText-primary': { color: 'primary.light', fontWeight: 700 },
                    },
                    '&:hover': { bgcolor: surface.hover },
                  }}
                >
                  <Tooltip title={collapsed ? label : ''} placement="right">
                    <ListItemIcon sx={{ minWidth: 0, mr: collapsed ? 0 : 1.5, color: 'text.secondary' }}>
                      {icon}
                    </ListItemIcon>
                  </Tooltip>
                  {!collapsed && (
                    <ListItemText
                      primary={label}
                      slotProps={{
                        primary: { sx: { fontSize: 13, fontWeight: 500 } }
                      }}
                    />
                  )}
                </ListItemButton>
              );
            })}
          </List>
        </Box>

        {!collapsed && (
          <>
            <Divider sx={{ borderColor: 'divider' }} />
            <Box sx={{ px: 2, py: 1.5 }}>
              <Typography variant="caption" sx={{
                color: "text.secondary"
              }}>
                Phase 4 ready
              </Typography>
            </Box>
          </>
        )}
      </Drawer>

      {/* ── Main ── */}
      <Box component="main" sx={{ flex: 1, mt: 8, ml: `${w}px`, transition: 'margin 0.2s ease', minHeight: '100vh' }}>
        {children}
      </Box>
    </Box>
  );
}
