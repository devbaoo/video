import { useState } from 'react'
import { ProjectsPage } from '@/pages/ProjectsPage'
import { ProjectDetailPage } from '@/pages/ProjectDetailPage'

interface SelectedProject {
  id: number
  name: string
}

function App() {
  const [selectedProject, setSelectedProject] = useState<SelectedProject | null>(null)

  function handleSelectProject(id: number, name: string) {
    setSelectedProject({ id, name })
  }

  return (
    <div className="min-h-screen bg-background">
      <header className="border-b bg-card px-6 py-3">
        <div className="mx-auto flex max-w-6xl items-center gap-3">
          <button
            onClick={() => setSelectedProject(null)}
            className="flex items-center gap-2 font-semibold text-foreground hover:opacity-80 transition-opacity"
          >
            <span className="text-xl">🎬</span>
            <span>Video Localization</span>
          </button>
          {selectedProject !== null && (
            <span className="text-muted-foreground text-sm">/ {selectedProject.name}</span>
          )}
        </div>
      </header>

      <main>
        {selectedProject === null ? (
          <ProjectsPage onSelectProject={handleSelectProject} />
        ) : (
          <ProjectDetailPage projectId={selectedProject.id} onBack={() => setSelectedProject(null)} />
        )}
      </main>
    </div>
  )
}

export default App
