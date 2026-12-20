import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.tsx'
import './index.css'
import './premium-components.css'

// Dark mode persistence before initial render
const savedTheme = localStorage.getItem('theme')
const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches
const isDarkInitial = savedTheme === 'dark' || ((!savedTheme || savedTheme === 'system') && prefersDark)
document.documentElement.classList.toggle('dark', isDarkInitial)
const themeMeta = document.querySelector('meta[name="theme-color"]')
if (themeMeta) {
  themeMeta.setAttribute('content', isDarkInitial ? '#0f172a' : '#1E40AF')
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
)
