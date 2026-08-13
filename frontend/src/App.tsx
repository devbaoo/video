import { useState } from 'react'
import { ProjectsPage } from '@/pages/ProjectsPage'
import { ProjectDetailPage } from '@/pages/ProjectDetailPage'

function App() {
  const [selectedProjectId, setSelectedProjectId] = useState<number | null>(null)

  if (selectedProjectId === null) {
    return <ProjectsPage onSelectProject={setSelectedProjectId} />
  }

  return <ProjectDetailPage projectId={selectedProjectId} onBack={() => setSelectedProjectId(null)} />
}

export default App
