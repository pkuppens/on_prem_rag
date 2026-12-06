import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { apiConfig } from './config/api'
import { installSessionInterceptors } from './utils/session'
import { ErrorBoundary } from './components/ErrorBoundary'

installSessionInterceptors(apiConfig.baseUrl)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
)
