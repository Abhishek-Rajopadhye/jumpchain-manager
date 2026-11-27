import { lazy, Suspense } from 'react'
import { Routes, Route } from 'react-router'
import { Box, CircularProgress } from '@mui/material'
import Layout from './components/layout/Layout'

// Route-level code splitting: each page is fetched the first time it is visited.
const Dashboard   = lazy(() => import('./pages/Dashboard'))
const Library     = lazy(() => import('./pages/Library'))
const Characters  = lazy(() => import('./pages/Characters'))
const KnowledgeGraph = lazy(() => import('./pages/KnowledgeGraph'))
const CharacterDetail = lazy(() => import('./pages/CharacterDetail'))
const JumpBuilder = lazy(() => import('./pages/JumpBuilder'))
const AIAssistant = lazy(() => import('./pages/AIAssistant'))
const Settings    = lazy(() => import('./pages/Settings'))

const PageLoader = (
  <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '50vh' }}>
    <CircularProgress size={32} />
  </Box>
)

export default function App() {
  return (
    <Layout>
      <Suspense fallback={PageLoader}>
        <Routes>
          <Route path="/"                element={<Dashboard />} />
          <Route path="/library"         element={<Library />} />
          <Route path="/characters"      element={<Characters />} />
          <Route path="/characters/:characterId" element={<CharacterDetail />} />
          <Route path="/jump/:sessionId" element={<JumpBuilder />} />
          <Route path="/graph"           element={<KnowledgeGraph />} />
          <Route path="/ai"              element={<AIAssistant />} />
          <Route path="/settings"        element={<Settings />} />
        </Routes>
      </Suspense>
    </Layout>
  )
}
