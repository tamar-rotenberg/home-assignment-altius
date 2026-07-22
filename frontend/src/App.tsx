import { ChatPanel } from './components/ChatPanel'
import { SyncBar } from './components/SyncBar'
import './App.css'

function App() {
  return (
    <div className="app-shell">
      <SyncBar />
      <ChatPanel />
    </div>
  )
}

export default App
