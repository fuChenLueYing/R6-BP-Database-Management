import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import { ApiSessionProvider } from './api/ApiSession'
import './styles.css'
import './pages.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ApiSessionProvider>
      <App />
    </ApiSessionProvider>
  </StrictMode>,
)
