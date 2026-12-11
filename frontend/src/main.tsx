import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import './m9.css'
import './premium.css'
import App from './App'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
