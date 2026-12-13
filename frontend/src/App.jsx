import { Loader2 } from 'lucide-react'
import { Navigate, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import Analysis from './pages/Analysis'
import Artifacts from './pages/Artifacts'
import Carving from './pages/Carving'
import Devices from './pages/Devices'
import HashSets from './pages/HashSets'
import Dashboard from './pages/Dashboard'
import Duplicates from './pages/Duplicates'
import Evidence from './pages/Evidence'
import Keywords from './pages/Keywords'
import Login from './pages/Login'
import Performance from './pages/Performance'
import Reports from './pages/Reports'
import SettingsPage from './pages/Settings'
import Timeline from './pages/Timeline'
import Workers from './pages/Workers'
import { AppProvider, useApp } from './store'

function Gate() {
  const { user, ready } = useApp()
  if (!ready) return <div className="flex h-full items-center justify-center text-muted"><Loader2 className="animate-spin" /></div>
  if (!user) return (
    <Routes>
      <Route path="*" element={<Login />} />
    </Routes>
  )
  return (
    <Routes>
      <Route path="/login" element={<Navigate to="/" replace />} />
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="evidence" element={<Evidence />} />
        <Route path="devices" element={<Devices />} />
        <Route path="carving" element={<Carving />} />
        <Route path="analysis" element={<Analysis />} />
        <Route path="hashsets" element={<HashSets />} />
        <Route path="artifacts" element={<Artifacts />} />
        <Route path="duplicates" element={<Duplicates />} />
        <Route path="keywords" element={<Keywords />} />
        <Route path="timeline" element={<Timeline />} />
        <Route path="workers" element={<Workers />} />
        <Route path="performance" element={<Performance />} />
        <Route path="reports" element={<Reports />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}

export default function App() {
  return <AppProvider><Gate /></AppProvider>
}
